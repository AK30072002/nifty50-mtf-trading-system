"""The 1-minute chart, and how it looked at one moment. Nothing after that moment is ever used."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import sqrt

import numpy as np

TF = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
OPEN = 13500                                                   # 9:15 AM in India, counted in UTC: candles begin with the market


@dataclass(frozen=True, slots=True)
class Bar:
    start: float
    open: float
    high: float
    low: float
    close: float

    @property
    def size(self) -> float:
        return self.high - self.low

    @property
    def side(self) -> int:
        return (self.close > self.open) - (self.close < self.open)

    @property
    def body(self) -> float:
        """Share of the candle between open and close."""
        return abs(self.close - self.open) / self.size if self.size else 0.0

    @property
    def top(self) -> float:
        """Share of the candle above its body, and `tail` below it."""
        return (self.high - max(self.open, self.close)) / self.size if self.size else 0.0

    @property
    def tail(self) -> float:
        return (min(self.open, self.close) - self.low) / self.size if self.size else 0.0


class Chart:
    def __init__(self, rows: list[list[float]], is_open: Callable[[float], bool] | None = None):
        """rows: time, open, high, low, close, rupees of each finished minute. Minutes when the market was closed are left out."""
        rows = sorted(r for r in rows if is_open is None or is_open(r[0]))
        x = np.array(rows, float).reshape(-1, 6)
        self.t, self.o, self.h, self.l, self.c, self.v = x.T
        self.r = np.diff(np.log(self.c), prepend=np.log(self.o[0])) if len(x) else np.zeros(0)

    def end(self, ts: float) -> int:
        """How many minutes were finished at this moment."""
        return int(np.searchsorted(self.t, ts - 60, "right"))

    def usual(self, ts: float, minutes: float) -> float:
        """What price normally moves in so many minutes, as a share, from the last four market days."""
        n = self.end(ts)
        r = self.r[max(0, n - 1440):n]
        return float(sqrt(np.mean(r ** 2) * minutes)) if len(r) > 60 else 0.0

    def ago(self, ts: float, minutes: float) -> float | None:
        n = int(np.searchsorted(self.t, ts - minutes * 60 - 60, "right"))
        return float(self.c[n - 1]) if n > 0 else None

    def moved(self, ts: float, price: float, minutes: float) -> tuple[float, float]:
        """The move over the last minutes in price, and in units of the usual move."""
        a, u = self.ago(ts, minutes), self.usual(ts, minutes)
        return (0.0, 0.0) if a is None or not u else (price - a, (price - a) / (u * price))

    def frame(self, tf: str, ts: float, price: float, n: int = 20) -> list[Bar]:
        """The last n candles as they stood at that second. The last one is the one still forming."""
        s, e = TF[tf], self.end(ts)
        a = max(0, e - (n + 1) * s // 60)
        k = ((self.t[a:e] - OPEN) // s).astype(int)
        out: list[Bar] = []
        if len(k):
            i = np.flatnonzero(np.diff(k, prepend=k[0] - 1))
            hi, lo = np.maximum.reduceat(self.h[a:e], i), np.minimum.reduceat(self.l[a:e], i)
            j = np.append(i[1:], len(k)) - 1
            out = [Bar(float(k[q] * s + OPEN), float(self.o[a:e][q]), float(x), float(y), float(self.c[a:e][z])) for q, x, y, z in zip(i, hi, lo, j)]
        now = int((ts - OPEN) // s) * s + OPEN
        if out and out[-1].start == now:
            b = out.pop()
            out.append(Bar(b.start, b.open, max(b.high, price), min(b.low, price), price))
        else:
            o = out[-1].close if out else price
            out.append(Bar(float(now), o, max(o, price), min(o, price), price))
        return out[-n:]

    def between(self, a: float, b: float) -> slice:
        return slice(int(np.searchsorted(self.t, a - 59, "left")), int(np.searchsorted(self.t, b, "right")))

    def touch(self, a: float, b: float, side: int, price: float, stop: float, target: float) -> tuple[str, float, float]:
        """What would have been reached first from `a` on: stop or target (distances)? In doubt within one minute it is the stop. Gives what, when and the move."""
        k = self.between(a + 60, b)
        for t, h, l, c in zip(self.t[k], self.h[k], self.l[k], self.c[k]):  # noqa: E741
            bad, good = (price - l, h - price) if side > 0 else (h - price, price - l)
            if bad >= stop:
                return "stop", float(t), -stop
            if good >= target:
                return "target", float(t), target
        c = self.c[k]
        return ("time", b, side * (float(c[-1]) - price)) if len(c) else ("time", b, 0.0)

    def reach(self, a: float, b: float, side: int, price: float) -> tuple[float, float]:
        """The furthest move for and against, between two moments."""
        k = self.between(a, b)
        if k.stop <= k.start:
            return 0.0, 0.0
        up, down = float(self.h[k].max()) - price, price - float(self.l[k].min())
        return (up, down) if side > 0 else (down, up)

    def turns(self, ts: float, price: float) -> list[tuple[float, str]]:
        """Highs and lows of finished 1- and 4-hour candles where price turned round."""
        out = []
        for tf, n in (("1h", 72), ("4h", 40)):
            b = self.frame(tf, ts, price, n + 1)[:-1]
            for i in range(2, len(b) - 2):
                near = [*b[i - 2:i], *b[i + 1:i + 3]]
                if b[i].high > max(x.high for x in near):
                    out.append((b[i].high, f"{tf} high"))
                if b[i].low < min(x.low for x in near):
                    out.append((b[i].low, f"{tf} low"))
        return out


def shape(b: Bar, usual: float) -> str:
    """One candle in words."""
    if not b.size:
        return "no movement"
    big = "very large" if b.size > 2 * usual else "large" if b.size > 1.3 * usual else "small" if b.size < 0.6 * usual else "normal"
    col = "green" if b.side > 0 else "red" if b.side < 0 else "flat"
    say = f"{big} {col}"
    if b.tail >= 0.5:
        return f"{say}, long wick below: pushed down and bought back"
    if b.top >= 0.5:
        return f"{say}, long wick above: pushed up and sold back"
    if b.body < 0.2:
        return f"{say}, almost no body: neither side won"
    if b.body >= 0.7:
        return f"{say}, full body: {'buyers' if b.side > 0 else 'sellers'} in control to the end"
    return f"{say}, wicks on both sides"


def pattern(bars: list[Bar]) -> str:
    """The best known two- and three-candle shapes, on finished candles and the one still forming."""
    if len(bars) < 4:
        return ""
    a, b, c = bars[-3:]
    if b.side * c.side < 0 and c.body >= 0.5 and abs(c.close - c.open) > abs(b.close - b.open) and c.side * (c.close - b.open) >= 0:
        return f"{'rising' if c.side > 0 else 'falling'} engulfing candle"
    if c.high <= b.high and c.low >= b.low:
        return "inside the candle before it: waiting"
    if a.side == b.side == c.side != 0 and min(x.body for x in (a, b, c)) >= 0.4:
        return f"three {'green' if a.side > 0 else 'red'} candles in a row"
    if c.low < b.low and c.close > b.low and c.tail >= 0.4:
        return "went below the last low and came back"
    if c.high > b.high and c.close < b.high and c.top >= 0.4:
        return "went above the last high and came back"
    if c.high > b.high and c.low < b.low:
        return "wider than the candle before it on both sides"
    return ""
