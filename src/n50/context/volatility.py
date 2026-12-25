"""How far prices are likely to move from now on, and what the option price assumes.

The forecast mixes the last 5 minutes, the last half hour, today, yesterday, the last week and India VIX.
Weights were fitted on 1-minute NIFTY data from 2011 to 2023. Fitted on 2011-2016 alone and tested on
2017-2023, its error over the next half hour was 29% lower than using the average 5-minute range.

Speeds are variances: (0.01%)^2 for an average 5 minutes of the session.
"""
from __future__ import annotations

from collections import deque
from datetime import date, timedelta
from math import exp, log, sqrt

import numpy as np

from ..market.clock import hours_for, is_trading_day, ist_date
from ..market.model import ClosedCandle

# How lively each 5 minutes from 9:15 AM is, against the average of the day.
CURVE = np.array([
    8.44, 2.83, 1.88, 1.94, 1.47, 1.29, 1.26, 1.10, 0.97, 1.03, 0.91, 0.83, 0.87, 0.77, 0.69, 0.76, 0.69, 0.65, 0.67, 0.60, 0.62, 0.65, 0.63, 0.60, 0.62,
    0.57, 0.57, 0.64, 0.61, 0.55, 0.58, 0.52, 0.55, 0.64, 0.55, 0.56, 0.61, 0.58, 0.55, 0.74, 0.67, 0.64, 0.66, 0.63, 0.68, 0.79, 0.72, 0.73, 0.81, 0.75,
    0.74, 0.99, 0.91, 0.90, 0.93, 0.93, 0.93, 1.09, 1.01, 0.99, 1.10, 1.07, 1.07, 1.41, 1.16, 1.16, 1.21, 1.04, 1.10, 1.45, 1.12, 0.95, 0.82, 0.58, 0.62])
WITH_VIX = (0.044, 0.210, 0.312, 0.147, 0.089, 0.237, -0.245)   # last 5 min, last 30 min, today, yesterday, last 5 days, VIX, constant
NO_VIX = (0.046, 0.218, 0.349, 0.174, 0.163, 0.0, 0.365)
SLOT = 300
IN_SESSION = 0.66        # share of NIFTY's daily movement that happens while the market is open; the rest is overnight
DAYS = 252


def curve_between(a: float, b: float) -> float:
    """Average 5-minute periods' worth of movement between two times on the same day."""
    o = hours_for(ist_date(a)).open
    edges = np.arange(len(CURVE) + 1) * SLOT + o
    total = np.concatenate([[0.0], np.cumsum(CURVE)])
    x, y = np.interp([a, max(a, b)], edges, total)
    return float(y - x)


def sessions_after(d: date, last: date) -> int:
    """Trading days after d, up to and including last."""
    n = 0
    while d < last:
        d += timedelta(days=1)
        n += is_trading_day(d)
    return n


def years_left(now: float, expiry: float, even: bool = False) -> float:
    """Time to expiry on the trading clock. Options lose little value at a weekend and a lot while the market moves.

    On five sets of real 1-minute option prices (2019 to 2021) this clock kept at-the-money volatility within 2% over the day.
    The calendar clock drifted by 7%. even=True spreads the day's loss evenly over the session, for comparison.
    """
    d = ist_date(now)
    h = hours_for(d)
    if now >= h.cash_close:
        today = 0.0
    elif even or now < h.open:
        today = min(1.0, (h.cash_close - now) / (h.cash_close - h.open))
    else:
        today = curve_between(now, h.cash_close) / curve_between(h.open, h.cash_close)
    return max((sessions_after(d, ist_date(expiry)) + IN_SESSION * today) / DAYS, 1e-6)


class VolForecast:
    """Feed it closed 1-minute candles of one symbol."""

    def __init__(self) -> None:
        self.days: deque[tuple[date, float]] = deque(maxlen=5)   # finished days and their average speed
        self.today: date | None = None
        self._slots: list[float] = []                             # finished 5-minute periods of today
        self._sum = 0.0
        self._slot = -1
        self._last: float | None = None
        self._cover = 0.0

    def minute(self, c: ClosedCandle) -> None:
        d = ist_date(c.start)
        if d != self.today:
            self._finish_day()
            self.today, self._slots, self._sum, self._slot, self._last, self._cover = d, [], 0.0, -1, None, 0.0
        k = int((c.start - hours_for(d).open) // SLOT)
        if not 0 <= k < len(CURVE):
            return
        if k != self._slot:
            self._finish_slot()
            self._slot = k
        move = 1e4 * log(c.close / (self._last or c.open))
        self._last = c.close
        self._sum += move * move
        if (c.end - hours_for(d).open) % SLOT == 0:
            self._finish_slot()

    def _finish_slot(self) -> None:
        if self._slot >= 0:
            self._slots.append(self._sum / CURVE[self._slot])
            self._cover += CURVE[self._slot]
        self._sum, self._slot = 0.0, -1

    def _finish_day(self) -> None:
        self._finish_slot()
        if self.today is not None and len(self._slots) >= 30:
            self.days.append((self.today, sum(self._slots) / len(self._slots)))

    def speed(self, vix: float | None = None) -> float | None:
        """Variance expected in an average 5 minutes over the next two hours or so."""
        if not self.days:
            return None
        week = sum(v for _, v in self.days) / len(self.days)
        yesterday, s = self.days[-1][1], self._slots
        now5 = s[-1] if s else yesterday
        half = sum(s[-6:]) / len(s[-6:]) if s else yesterday
        today = sum(s) / len(s) if s else yesterday
        w = WITH_VIX if vix else NO_VIX
        x = [now5, half, today, yesterday, week, (vix or 1.0) ** 2 * 1e4 / DAYS / len(CURVE)]
        return exp(sum(a * log(max(v, 1e-3)) for a, v in zip(w, x)) + w[-1])

    def move(self, now: float, until: float, vix: float | None = None) -> float | None:
        """One standard deviation of the move between now and `until`, as a share of the price."""
        v = self.speed(vix)
        return None if v is None else sqrt(v * curve_between(now, until)) / 1e4

    def yearly(self, vix: float | None = None) -> float | None:
        """The forecast on the scale of implied volatility, so the two can be compared."""
        v = self.speed(vix)
        return None if v is None else sqrt(v * len(CURVE) / IN_SESSION * DAYS) / 1e4
