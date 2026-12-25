"""What a trade is worth on average, before it is taken.

1. The forecast movement and the live odds give the chance of every ending: stop, target, or the clock.
   The price is moved step by step on a grid, up or down, until each path has ended.
2. Each ending is priced with Black-Scholes at that moment, so time decay is paid for.
3. Charges, the bid-ask gap and slippage come off.

The average over all endings decides whether the trade is worth taking and which strike and expiry to buy.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import ceil, log, sqrt

import numpy as np

from ..context.options import Contract, PickRules, implied_vol
from ..context.volatility import CURVE, SLOT, years_left
from ..market.clock import hours_for, ist_date
from ..risk.costs import OPTIONS, round_trip

BINS = 12
# The forecast can be wrong: slower, as expected, or faster (size of moves, chance). On average the variance is the forecast.
# This spread matched 4,000 real moments best: 58% stop, 12% target, 30% time forecast for a 2-to-6 trade; 57%, 13%, 29% happened.
SPREAD = ((0.690, 0.25), (0.936, 0.5), (1.331, 0.25))


@dataclass(frozen=True, slots=True)
class Endings:
    """Every way a trade can end. Distances are in points in our favour."""

    move: np.ndarray
    time: np.ndarray
    chance: np.ndarray
    kind: np.ndarray        # 0 stop, 1 target, 2 time

    def share(self, kind: int) -> float:
        return float(self.chance[self.kind == kind].sum())


@dataclass(frozen=True, slots=True)
class Value:
    contract: Contract
    average: float          # rupees for one lot, after all costs
    win: float              # chance of ending with a profit
    target: float           # chance of reaching the target
    worst: float            # average loss in the worst 5% of endings, as a positive number
    spread: float           # standard deviation in rupees
    loss: float             # rupees lost if the stop is hit straight away
    iv: float
    pay: np.ndarray
    chance: np.ndarray

    def growth(self, capital: float, lots: int = 1) -> float:
        """Average growth of the account from this bet. Kelly's rule says never bet past its peak."""
        return float(np.dot(self.chance, np.log(np.maximum(1 + lots * self.pay / capital, 0.02))))

    def best_lots(self, capital: float, most: int) -> int:
        """Half of the bet that would grow the account fastest, because the odds are only an estimate."""
        g = [0.0] + [self.growth(capital, n) for n in range(1, 2 * most + 1)]
        return min(most, int(np.argmax(g)) // 2)

    def capital_needed(self) -> float | None:
        """Smallest account for which one lot is a sensible bet."""
        if self.average <= 0:
            return None
        lo, hi = self.loss, 1e9
        for _ in range(60):
            mid = sqrt(lo * hi)
            lo, hi = (lo, mid) if self.growth(mid) > 0 else (mid, hi)
        return hi


@lru_cache(maxsize=4096)
def _grid(size: float, target: float, push: float, lasts: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Chance of ending at the stop and target in each time bin, and where the rest finish.

    Everything is measured in stop distances: size is one standard deviation of the move until the time exit.
    push is the average drift per unit of variance; it stops after the share `lasts` of the movement.
    """
    var = size * size
    down = max(6, ceil(7 / size))
    dx = 1 / down
    up = max(1, round(min(target, 7 * size + abs(push) * var) / dx))
    n = ceil(max(BINS, 3 * var / dx ** 2) / BINS) * BINS
    q = var / n / dx ** 2
    drift = max(-0.9 * q, min(0.9 * q, push * var / n / dx))
    p = np.zeros(down + up + 1)
    p[down] = 1.0
    at_stop, at_target = np.zeros(BINS), np.zeros(BINS)
    for k in range(n):
        i = k * BINS // n
        d = drift if k < lasts * n else 0.0
        a, b = (q + d) / 2, (q - d) / 2
        inner = p[1:-1]
        new = p.copy()
        new[1:-1] = inner * (1 - a - b)
        new[2:] += a * inner
        new[:-2] += b * inner
        at_stop[i] += new[0]
        at_target[i] += new[-1]
        new[0] = new[-1] = 0.0
        p = new
    return at_stop, at_target, (np.arange(down + up + 1) - down) * dx, p


def _r(x: float) -> float:
    """Three significant digits, so that near-equal questions share one answer."""
    return float(f"{x:.3g}")


def endings(now: float, until: float, spot: float, stop: float, target: float, sd: float, push: float, lasts: float = 1e9) -> Endings:
    """stop and target are distances in points. sd is the forecast move until the time exit in points.
    push is k from the odds: the chance of +d before -d is 1 / (1 + exp(-k d)). It acts for `lasts` seconds."""
    o = hours_for(ist_date(now)).open
    fine = np.linspace(now, max(until, now + 1), 121)
    cover = np.interp(fine, np.arange(len(CURVE) + 1) * SLOT + o, np.concatenate([[0.0], np.cumsum(CURVE)]))
    share = (cover - cover[0]) / max(cover[-1] - cover[0], 1e-9)
    when = np.interp((np.arange(BINS) + 0.5) / BINS, share, fine)   # clock time at which each share of the movement is done
    on = float(np.interp(now + lasts, fine, share))
    m, t, c, kind = [], [], [], []
    for size, w in SPREAD:
        s, g, x, rest = _grid(_r(max(0.02, min(size * sd / stop, 40.0))), _r(target / stop), _r(push * stop / 2), round(on, 2))
        keep = rest > 1e-9
        m += [np.full(BINS, -stop), np.full(BINS, target), x[keep] * stop]
        t += [when, when, np.full(keep.sum(), until)]
        c += [w * s, w * g, w * rest[keep]]
        kind += [np.zeros(BINS, int), np.ones(BINS, int), np.full(keep.sum(), 2)]
    c = np.concatenate(c)
    return Endings(np.concatenate(m), np.concatenate(t), c / c.sum(), np.concatenate(kind))


def _cdf(x: np.ndarray) -> np.ndarray:
    """Normal distribution, accurate to 0.0000001 (Abramowitz and Stegun 26.2.17)."""
    k = 1 / (1 + 0.2316419 * np.abs(x))
    tail = np.exp(-x * x / 2) * 0.3989422804 * k * (0.319381530 + k * (-0.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))))
    return np.where(x >= 0, 1 - tail, tail)


def _price(s: np.ndarray, k: float, t: np.ndarray, vol: float, call: bool) -> np.ndarray:
    q = vol * np.sqrt(t)
    d1 = np.log(s / k) / q + q / 2
    w = 1 if call else -1
    return w * (s * _cdf(w * d1) - k * _cdf(w * (d1 - q)))


def worth(c: Contract, spot: float, side: int, e: Endings, now: float, slippage: float) -> Value | None:
    """Average result of buying one lot now and selling at each ending."""
    ask, bid = c.ask or c.ltp, c.bid or c.ltp
    mid = (ask + bid) / 2
    iv = implied_vol(mid, spot, c.strike, years_left(now, c.expiry), 0.0, c.call)
    if iv is None or not 0.01 < iv < 3:
        return None
    left = np.array([years_left(t, c.expiry) for t in e.time]) if len(set(e.time)) > BINS + 1 else _left(e.time, c.expiry)
    out = np.maximum(0.05, _price(spot + side * e.move, c.strike, left, iv, c.call) - (ask - bid) / 2 - slippage)
    buy = ask + slippage
    pay = _net(buy, out, c.lot)
    avg = float(np.dot(e.chance, pay))
    order = np.argsort(pay)
    cum = np.cumsum(e.chance[order])
    tail = np.minimum(e.chance[order], np.maximum(0.0, 0.05 - (cum - e.chance[order])))
    stop = e.move[e.kind == 0][0]
    at_stop = max(0.05, float(_price(np.array([spot + side * stop]), c.strike, np.array([years_left(now, c.expiry)]), iv, c.call)[0]) - (ask - bid) / 2 - slippage)
    return Value(c, avg, float(e.chance[pay > 0].sum()), e.share(1), -float(np.dot(tail, pay[order]) / 0.05), float(np.sqrt(np.dot(e.chance, (pay - avg) ** 2))),
                 -float(_net(buy, np.array([at_stop]), c.lot)[0]), iv, pay, e.chance)


def _left(times: np.ndarray, expiry: float) -> np.ndarray:
    """years_left for many times that share few distinct values."""
    known = {t: years_left(t, expiry) for t in set(times)}
    return np.array([known[t] for t in times])


def _net(buy: float, out: np.ndarray, lot: int) -> np.ndarray:
    a, b = round_trip(buy, 0.0, lot, OPTIONS), round_trip(buy, 1.0, lot, OPTIONS)   # charges are a straight line in the selling price
    return (out - buy) * lot - (a + (b - a) * out)


def best_contract(chain: list[Contract], spot: float, side: int, e: Endings, now: float, *, max_outlay: float, max_loss: float, slippage: float,
                  near: float = 0.03, rules: PickRules = PickRules()) -> tuple[Value | None, str]:
    """The contract with the highest average result among those the account can afford. near is how far the strike may be from the price."""
    best, why = None, {}
    for c in chain:
        if c.call is not (side > 0) or c.expiry <= now or not (c.ask or c.ltp):
            continue
        price = c.ask or c.ltp
        if abs(c.strike - spot) > near * spot:
            continue
        bad = ("premium too small" if price < rules.min_premium else "one lot costs too much" if price * c.lot > max_outlay else
               "spread too wide" if c.spread > rules.max_spread_share * price else "open interest too low" if c.oi < rules.min_oi else None)
        v = None if bad else worth(c, spot, side, e, now, slippage)
        if v is not None and v.loss > max_loss:
            bad = "one lot is too big for the risk limit"
        if bad or v is None:
            why[bad or "no usable price"] = why.get(bad or "no usable price", 0) + 1
            continue
        if best is None or v.average > best.average:
            best = v
    return (best, "ok") if best else (None, max(why, key=why.get) if why else "no contract near the price")


def push_from(p_up: float, barrier: float) -> float:
    """Turns the chance of +barrier before -barrier into the steady push used above, per point."""
    p = min(max(p_up, 1e-6), 1 - 1e-6)
    return log(p / (1 - p)) / barrier


def market_vol(chain: list[Contract], spot: float, now: float) -> float | None:
    """What option prices near the money assume, on the trading clock, so that it compares with the forecast."""
    got = []
    for c in sorted((c for c in chain if c.ltp or c.ask), key=lambda c: abs(c.strike - spot))[:4]:
        iv = implied_vol((c.ask + c.bid) / 2 if c.ask and c.bid else c.ltp, spot, c.strike, years_left(now, c.expiry), 0.0, c.call)
        got += [iv] if iv else []
    return sum(got) / len(got) if got else None
