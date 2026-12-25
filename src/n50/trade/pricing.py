"""Where option prices come from. Live uses Groww's chain; tests and the demo use a model."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Protocol

from ..context.options import YEAR, Contract, black_scholes
from ..market.clock import hours_for, is_trading_day, ist_date, prev_trading_day


class OptionSource(Protocol):
    def chain(self, underlying: str, spot: float, now: float) -> list[Contract]: ...
    def quote(self, c: Contract, spot: float, now: float) -> tuple[float, float]: ...


def _shift(d: date) -> date:
    return d if is_trading_day(d) else prev_trading_day(d)


def weekly_expiry(d: date) -> date:
    """NIFTY options expire on Tuesday, or the trading day before a holiday."""
    t = d + timedelta(days=(1 - d.weekday()) % 7)
    e = _shift(t)
    return e if e >= d else _shift(t + timedelta(days=7))


def monthly_expiry(d: date) -> date:
    y, m = d.year, d.month
    while True:
        last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        e = _shift(last - timedelta(days=(last.weekday() - 1) % 7))
        if e >= d:
            return e
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def expiry_ts(d: date) -> int:
    return hours_for(d).expiring_close


def nearest(chain: list[Contract]) -> list[Contract]:
    """Only the contracts of the first expiry."""
    first = min((c.expiry for c in chain), default=0)
    return [c for c in chain if c.expiry == first]


class ModelOptions:
    """Black-Scholes prices with a simple spread. Good for testing logic, not a record of real fills."""

    def __init__(self, iv: float = 0.14, stock_iv: float = 0.24, rate: float = 0.06):
        self.iv, self.stock_iv, self.rate = iv, stock_iv, rate

    def years(self, now: float, expiry: float) -> float:
        return (expiry - now) / YEAR

    def vol(self, underlying: str, now: float) -> float:
        return self.iv if underlying == "NIFTY" else self.stock_iv

    def chain(self, underlying: str, spot: float, now: float) -> list[Contract]:
        d = ist_date(now)
        if underlying == "NIFTY":
            step, lot = 50.0, 65
            first = weekly_expiry(d + timedelta(days=1))   # never a contract that expires today
            ends = [first, weekly_expiry(first + timedelta(days=1))]
        else:
            step = next((s for lim, s in ((250, 2.5), (500, 5), (1000, 10), (2500, 20), (5000, 50)) if spot < lim), 100.0)
            lot = max(1, round(600_000 / spot / 25) * 25)
            e = monthly_expiry(d)
            ends = [monthly_expiry(e + timedelta(days=1)) if (e - d).days <= 1 else e]
        mid = round(spot / step) * step
        vol = self.vol(underlying, now)
        out = []
        for e in ends:
            x = expiry_ts(e)
            for i in range(-12, 13):
                k = mid + i * step
                for call in (True, False):
                    g = black_scholes(spot, k, self.years(now, x), self.rate, vol, call)
                    c = Contract(f"{underlying} {e:%d %b} {k:g} {'CE' if call else 'PE'}", underlying, k, call, x, lot,
                                 g.price, oi=1_500_000 * 2.718 ** (-0.02 * i * i) * (1.3 if (i > 0) == call else 0.7),
                                 iv=vol, delta=g.delta, gamma=g.gamma)
                    c.bid, c.ask = self._spread(g.price, underlying)
                    out.append(c)
        return out

    @staticmethod
    def _spread(p: float, underlying: str) -> tuple[float, float]:
        half = max(0.05, p * (0.001 if underlying == "NIFTY" else 0.006))
        return max(0.05, p - half), p + half

    def quote(self, c: Contract, spot: float, now: float) -> tuple[float, float]:
        p = black_scholes(spot, c.strike, self.years(now, c.expiry), self.rate, self.vol(c.underlying, now), c.call).price
        return self._spread(p, c.underlying)
