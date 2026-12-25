"""Long history from downloaded minute files, tested in blocks at today's price level.

Two things go wrong easily with downloaded files, so both are explicit here:
  label   some files stamp a minute with its start (09:15), others with its end (09:16)
  scale   NIFTY was near 6,000 in 2011. Charges, lot size and the rupee risk limit belong to
          today's level, so each block is scaled to it. Percentage moves do not change.
"""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

from ..context.volatility import years_left
from ..market.clock import in_session, ist_date
from ..market.model import ClosedCandle
from ..trade.pricing import ModelOptions


def _epoch(day: str, hhmm: str) -> int:
    d = date(int(day[:4]), int(day[4:6]), int(day[6:8]))
    return (d.toordinal() - 719163) * 86400 + int(hhmm[:2]) * 3600 + int(hhmm[3:5]) * 60 - 19800


def read_minutes(paths: Iterable[str | Path], symbol: str, label: str = "end") -> list[ClosedCandle]:
    """Reads lines of SYMBOL,YYYYMMDD,HH:MM,open,high,low,close[,volume]. The first copy of a minute wins."""
    if label not in ("start", "end"):
        raise ValueError("label must be start or end")
    back = 60 if label == "end" else 0
    out: dict[int, ClosedCandle] = {}
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                p = line.strip().split(",")
                try:
                    s = _epoch(p[1], p[2]) - back
                    o, h, l, c = map(float, p[3:7])
                    v = float(p[7]) if len(p) > 7 and p[7] else 0.0
                except (ValueError, IndexError):
                    continue  # headers and damaged lines
                if s in out or not in_session(s, "CASH") or not 0 < l <= min(o, c) <= max(o, c) <= h:
                    continue
                out[s] = ClosedCandle(symbol, "1m", s, s + 60, o, h, l, c, v)
    return [out[k] for k in sorted(out)]


def scaled(candles: Iterable[ClosedCandle], factor: float) -> list[ClosedCandle]:
    return [replace(c, open=c.open * factor, high=c.high * factor, low=c.low * factor, close=c.close * factor) for c in candles]


def blocks(candles: list[ClosedCandle], days: int = 60, warm_days: int = 120, level: float | None = 26000.0
           ) -> Iterator[tuple[int, list[ClosedCandle]]]:
    """Yields (first second that counts, candles). Earlier candles in each block only warm the signals up."""
    starts: list[int] = []
    last = None
    for i, c in enumerate(candles):
        d = ist_date(c.start)
        if d != last:
            starts.append(i)
            last = d
    for n in range(warm_days, len(starts), days):
        a, b = starts[n - warm_days], starts[n + days] if n + days < len(starts) else len(candles)
        part = candles[a:b]
        if level:
            part = scaled(part, level / candles[starts[n]].open)
        yield candles[starts[n]].start, part


class VixOptions(ModelOptions):
    """Model prices whose volatility follows India VIX minute by minute.

    Checked against real 1-minute NIFTY option prices on four days (2019 to 2021): price changes over
    15 to 60 minutes match at 0.95 to 0.97, and winning moves come out about 10% too large. At-the-money
    weekly volatility averaged 0.92 of VIX, which is the default ratio.
    """

    def __init__(self, vix: list[ClosedCandle], ratio: float = 0.92, clock: str = "calendar", **kw):
        """clock: how options lose value. "trading" follows the market's movement, "even" is steady over each session, "calendar" never stops."""
        super().__init__(**kw)
        self.clock = clock
        self._t = [c.end for c in vix]
        self._v = [c.close / 100 * ratio for c in vix]

    def years(self, now: float, expiry: float) -> float:
        return super().years(now, expiry) if self.clock == "calendar" else years_left(now, expiry, self.clock == "even")

    def vol(self, underlying: str, now: float) -> float:
        i = bisect_right(self._t, now) - 1  # only values already known at that moment
        if underlying != "NIFTY" or i < 0:
            return super().vol(underlying, now)
        return self._v[i]


class BreadthHistory:
    """50-stock agreement for past minutes. A reading counts only once its minute has closed."""

    def __init__(self, end: list[int], up: list[float], down: list[float], covered: list[float], concentration: list[float],
                 need: float = 0.55, max_concentration: float = 0.80):
        self._t, self._rows = end, list(zip(up, down, covered, concentration))
        self.need, self.max_concentration = need, max_concentration
        self._now = 0.0

    def at(self, ts: float) -> None:
        self._now = ts

    def allows(self, side: int) -> tuple[bool, str]:
        i = bisect_right(self._t, self._now) - 1
        if i < 0 or self._now - self._t[i] > 300 or self._rows[i][2] < 0.8:
            return True, "50-stock check not available"
        up, down, _, top5 = self._rows[i]
        share = up if side > 0 else down
        if share < self.need:
            return False, f"only {share:.0%} of index weight agrees"
        if top5 > self.max_concentration:
            return False, f"five stocks supply {top5:.0%} of the move"
        return True, f"{share:.0%} of index weight agrees"
