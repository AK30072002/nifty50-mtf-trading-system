"""Option pricing, Greeks and what the option chain says (images 2 and 3, videos 8, 10, 11, 14)."""
from __future__ import annotations

from dataclasses import dataclass
from math import erf, exp, log, pi, sqrt

import numpy as np

YEAR = 365.0 * 86400


def _N(x: float) -> float:
    return 0.5 * (1 + erf(x / sqrt(2)))


def _n(x: float) -> float:
    return exp(-0.5 * x * x) / sqrt(2 * pi)


@dataclass(frozen=True, slots=True)
class Greeks:
    price: float
    delta: float
    gamma: float
    theta: float  # per calendar day
    vega: float   # per volatility point
    rho: float    # per rate point
    vanna: float


def black_scholes(s: float, k: float, t: float, r: float, vol: float, call: bool = True) -> Greeks:
    """t in years."""
    if t <= 0 or vol <= 0:
        v = max(s - k, 0.0) if call else max(k - s, 0.0)
        d = (1.0 if s > k else 0.0) if call else (-1.0 if s < k else 0.0)
        return Greeks(v, d, 0, 0, 0, 0, 0)
    q = vol * sqrt(t)
    d1 = (log(s / k) + (r + vol * vol / 2) * t) / q
    d2 = d1 - q
    df = exp(-r * t)
    w = 1 if call else -1
    price = w * (s * _N(w * d1) - k * df * _N(w * d2))
    theta = (-s * _n(d1) * vol / (2 * sqrt(t)) - w * r * k * df * _N(w * d2)) / 365
    return Greeks(price, w * _N(w * d1), _n(d1) / (s * q), theta, s * _n(d1) * sqrt(t) / 100,
                  w * k * t * df * _N(w * d2) / 100, -_n(d1) * d2 / vol)


def implied_vol(price: float, s: float, k: float, t: float, r: float, call: bool = True) -> float | None:
    lo, hi = 1e-4, 5.0
    if t <= 0 or price <= black_scholes(s, k, t, r, lo, call).price + 1e-9 or price >= s:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if black_scholes(s, k, t, r, mid, call).price > price:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def binomial(s, k, t, r, vol, call=True, steps=1000, american=False) -> float:
    dt = t / steps
    u = exp(vol * sqrt(dt))
    p = (exp(r * dt) - 1 / u) / (u - 1 / u)
    w = 1 if call else -1
    j = np.arange(steps + 1)
    v = np.maximum(w * (s * u ** (2.0 * j - steps) - k), 0)
    for i in range(steps - 1, -1, -1):
        v = exp(-r * dt) * (p * v[1:] + (1 - p) * v[:-1])
        if american:
            v = np.maximum(v, w * (s * u ** (2.0 * np.arange(i + 1) - i) - k))
    return float(v[0])


def monte_carlo(s, k, t, r, vol, call=True, paths=200_000, seed=7) -> tuple[float, float]:
    """Price and standard error."""
    z = np.random.default_rng(seed).standard_normal(paths // 2)
    z = np.concatenate([z, -z])
    st = s * np.exp((r - vol * vol / 2) * t + vol * sqrt(t) * z)
    pay = np.maximum((st - k) if call else (k - st), 0) * exp(-r * t)
    return float(pay.mean()), float(pay.std() / sqrt(len(pay)))


def parity_gap(call: float, put: float, s: float, k: float, t: float, r: float) -> float:
    """Call minus put should equal spot minus the discounted strike. Large gaps mean bad quotes."""
    return (call - put) - (s - k * exp(-r * t))


def realised_vol(closes: list[float], bar_seconds: int, session_seconds: int = 22500) -> float | None:
    """Annual volatility from the sum of squared moves (video 20)."""
    if len(closes) < 30:
        return None
    x = np.diff(np.log(np.asarray(closes, float)))
    return float(sqrt(np.mean(x * x) * session_seconds / bar_seconds * 252))


@dataclass(slots=True)
class Contract:
    symbol: str
    underlying: str
    strike: float
    call: bool
    expiry: int          # epoch of the last trading moment
    lot: int
    ltp: float
    bid: float = 0.0
    ask: float = 0.0
    oi: float = 0.0
    volume: float = 0.0
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    token: str = ""

    @property
    def spread(self) -> float:
        return self.ask - self.bid if self.ask and self.bid else 0.0


@dataclass(frozen=True, slots=True)
class ChainView:
    pcr: float | None
    call_wall: float | None       # strike with most call interest above spot
    put_wall: float | None
    call_wall_ratio: float | None
    put_wall_ratio: float | None
    gamma_exposure: float | None  # rupees per 1% move, assuming dealers are long calls and short puts
    atm_iv: float | None
    expected_move: float | None   # one standard deviation to expiry, in points
    parity_flags: tuple[float, ...]


def read_chain(chain: list[Contract], spot: float, now: float, rate: float = 0.06) -> ChainView:
    calls = {c.strike: c for c in chain if c.call}
    puts = {c.strike: c for c in chain if not c.call}
    if not calls or not puts:
        return ChainView(None, None, None, None, None, None, None, None, ())
    co, po = sum(c.oi for c in calls.values()), sum(c.oi for c in puts.values())
    above = [k for k in calls if k >= spot and calls[k].oi]
    below = [k for k in puts if k <= spot and puts[k].oi]
    cw = max(above, key=lambda k: calls[k].oi, default=None)
    pw = max(below, key=lambda k: puts[k].oi, default=None)
    ratio = lambda a, b: a.oi / b.oi if b is not None and b.oi else None  # noqa: E731
    gex = None
    if any(c.gamma for c in chain):
        gex = sum((1 if c.call else -1) * (c.gamma or 0) * c.oi * spot * spot * 0.01 for c in chain)
    both = sorted(set(calls) & set(puts), key=lambda k: abs(k - spot))
    iv = move = None
    flags = []
    if both:
        a = both[0]
        ivs = [x for x in (calls[a].iv, puts[a].iv) if x]
        iv = sum(ivs) / len(ivs) if ivs else None
        t = max(calls[a].expiry - now, 0) / YEAR
        if iv and t:
            move = spot * iv * sqrt(t)
        # Compare each strike's parity with the money strike, so the futures premium cancels out.
        base = parity_gap(calls[a].ltp, puts[a].ltp, spot, a, t, rate)
        for k in both[:9]:
            if calls[k].ltp and puts[k].ltp:
                g = parity_gap(calls[k].ltp, puts[k].ltp, spot, k, t, rate) - base
                if abs(g) > max(0.0006 * spot, 3 * (calls[k].spread + puts[k].spread)):
                    flags.append(k)
    return ChainView(po / co if co else None, cw, pw, ratio(calls[cw], puts.get(cw)) if cw else None,
                     ratio(puts[pw], calls.get(pw)) if pw else None, gex, iv, move, tuple(flags))


@dataclass(frozen=True, slots=True)
class PickRules:
    delta_lo: float = 0.40
    delta_hi: float = 0.65
    max_spread_share: float = 0.03   # of premium
    min_oi: float = 50_000
    min_premium: float = 5.0


def pick_option(chain: list[Contract], spot: float, long: bool, max_outlay: float, now: float,
                rules: PickRules = PickRules(), cheap: bool = False, rate: float = 0.06) -> tuple[Contract | None, str]:
    """Best affordable contract to buy: calls for longs, puts for shorts."""
    why: dict[str, int] = {}
    best, score = None, 1e18
    for c in chain:
        if c.call is not long or c.expiry <= now:
            continue
        price = c.ask or c.ltp
        d = c.delta
        if d is None:
            iv = c.iv or implied_vol(c.ltp, spot, c.strike, (c.expiry - now) / YEAR, rate, c.call)
            if not iv:
                continue
            d = black_scholes(spot, c.strike, (c.expiry - now) / YEAR, rate, iv, c.call).delta
        d = abs(d)
        lo, hi = (0.05, 0.40) if cheap else (rules.delta_lo, rules.delta_hi)
        bad = ("premium too small" if price < (0.5 if cheap else rules.min_premium) else
               "delta outside range" if not lo <= d <= hi else
               "one lot costs too much" if price * c.lot > max_outlay else
               "spread too wide" if not cheap and c.spread > rules.max_spread_share * price else
               "open interest too low" if c.oi < rules.min_oi else None)
        if bad:
            why[bad] = why.get(bad, 0) + 1
            continue
        s = -price if cheap else abs(d - 0.52) + 4 * c.spread / price
        if s < score:
            best, score = c, s
    if best:
        return best, "ok"
    near = [w for w in why if w != "delta outside range"]
    return None, max(near, key=why.get) if near else "no contract in the delta range"
