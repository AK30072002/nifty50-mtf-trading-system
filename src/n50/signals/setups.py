"""Single-timeframe setups from videos 3, 6, 9 and 12. All act on closed candles."""
from __future__ import annotations

from datetime import date

from ..market.clock import hours_for, ist_date
from ..market.model import ClosedCandle, Side
from .detectors import ValueArea, shares, value_area
from .idea import Idea
from .timeframe import TimeframeEngine


class DayLevels:
    """Previous day's high, low and value area, plus today's opening range and VWAP."""

    def __init__(self) -> None:
        self.day: date | None = None
        self.minutes: list[ClosedCandle] = []
        self.prev_high = self.prev_low = self.prev_close = None
        self.prev_area: ValueArea | None = None
        self.or_high = self.or_low = None
        self._pv = self._v = 0.0
        self.high = self.low = None

    def on_minute(self, c: ClosedCandle) -> None:
        d = ist_date(c.start)
        if d != self.day:
            if self.minutes:
                self.prev_high = max(k.high for k in self.minutes)
                self.prev_low = min(k.low for k in self.minutes)
                self.prev_close = self.minutes[-1].close
                self.prev_area = value_area(self.minutes)
            self.day, self.minutes = d, []
            self.or_high = self.or_low = self.high = self.low = None
            self._pv = self._v = 0.0
        self.minutes.append(c)
        self.high = c.high if self.high is None else max(self.high, c.high)
        self.low = c.low if self.low is None else min(self.low, c.low)
        w = c.volume or 1.0
        self._pv += w * (c.high + c.low + c.close) / 3
        self._v += w
        if c.end <= hours_for(d).open + 15 * 60:
            self.or_high = c.high if self.or_high is None else max(self.or_high, c.high)
            self.or_low = c.low if self.or_low is None else min(self.or_low, c.low)

    @property
    def vwap(self) -> float | None:
        return self._pv / self._v if self._v else None


def _idea(c, side, name, entry, stop, reward, reasons, atr, life, **kw) -> Idea | None:
    risk = side * (entry - stop)
    if risk <= 0:
        return None
    return Idea(c.symbol, side, name, entry, stop, entry + side * reward * risk, c.end, c.end + life,
                reasons, atr, needs_touch=False, **kw)


class FailedBreakout:
    """Video 6: a level breaks on heavy buying, the candle still closes weak, the next one confirms.

    With order-flow data it also needs a burst of buying at the high (trapped buyers).
    """

    name = "failed_breakout"

    def __init__(self, reward: float = 2.0):
        self.reward = reward
        self._watch: tuple[Side, ClosedCandle, str] | None = None

    def on_close(self, c: ClosedCandle, eng: TimeframeEngine, lv: DayLevels, flow=None) -> Idea | None:
        out = None
        if self._watch:
            side, w, why = self._watch
            self._watch = None
            confirmed = side * (c.close - w.close) > 0 and side * (c.close - c.open) > 0
            intact = side * ((c.low if side > 0 else c.high) - (w.low if side > 0 else w.high)) >= 0
            if confirmed and intact:
                ext = w.low if side > 0 else w.high
                out = _idea(c, side, self.name, c.close, ext - side * 0.1 * eng.atr, self.reward,
                            (why, "next candle confirmed"), eng.atr, 300)
        body, up, low = shares(c)
        highs = [(x, n) for x, n in ((eng.swing_high, "last swing high"), (lv.prev_high, "previous day's high"),
                                     (lv.or_high, "opening range high")) if x is not None]
        lows = [(x, n) for x, n in ((eng.swing_low, "last swing low"), (lv.prev_low, "previous day's low"),
                                    (lv.or_low, "opening range low")) if x is not None]
        if eng.atr and c.range >= 0.8 * eng.atr:
            hit = next((n for x, n in highs if c.high > x and c.close < x and c.open < x), None)
            if hit and up >= 0.5 and (flow is None or flow.trapped(c, Side.LONG) is not False):
                self._watch = (Side.SHORT, c, f"{hit} broken, then rejected with a long upper wick")
            hit = next((n for x, n in lows if c.low < x and c.close > x and c.open > x), None)
            if hit and low >= 0.5 and (flow is None or flow.trapped(c, Side.SHORT) is not False):
                self._watch = (Side.LONG, c, f"{hit} broken, then rejected with a long lower wick")
        return out


class ValueAreaBreak:
    """Video 12: rejection at a high, aggressive sellers absorbed, then one strong candle
    loses the previous day's value-area high. The aggression alone is not a signal."""

    name = "value_area_break"

    def __init__(self, reward: float = 2.0):
        self.reward = reward

    def on_close(self, c: ClosedCandle, eng: TimeframeEngine, lv: DayLevels) -> Idea | None:
        va = lv.prev_area
        if va is None or not eng.atr or len(eng.candles) < 4:
            return None
        body, _, _ = shares(c)
        if body < 0.6 or c.range < eng.atr:
            return None
        prev = eng.candles[-2]
        recent = list(eng.candles)[-4:]
        for side, line, label in ((Side.SHORT, va.high, "value-area high"), (Side.LONG, va.low, "value-area low")):
            if side * (c.close - line) > 0 and side * (prev.close - line) <= 0 and side * (c.close - c.open) > 0:
                ext = max(k.high for k in recent) if side < 0 else min(k.low for k in recent)
                return _idea(c, side, self.name, c.close, ext - side * 0.1 * eng.atr, self.reward,
                             (f"strong close through the previous day's {label}",), eng.atr, 300)
        return None


class OpeningRange:
    """Video 3: a 5-minute close outside the first 15 minutes, one trade a day per side."""

    name = "opening_range"

    def __init__(self, reward: float = 2.0):
        self.reward = reward
        self._done: tuple[date | None, set[Side]] = (None, set())

    def on_close(self, c: ClosedCandle, eng: TimeframeEngine, lv: DayLevels) -> Idea | None:
        d = ist_date(c.start)
        if self._done[0] != d:
            self._done = (d, set())
        o = hours_for(d).open
        if lv.or_high is None or not (o + 900 <= c.start < o + 105 * 60) or not eng.atr:
            return None
        for side, line in ((Side.LONG, lv.or_high), (Side.SHORT, lv.or_low)):
            if side in self._done[1] or side * (c.close - line) <= 0:
                continue
            self._done[1].add(side)
            mid = (lv.or_high + lv.or_low) / 2
            return _idea(c, side, self.name, c.close, mid, self.reward,
                         (f"5m close {'above' if side > 0 else 'below'} the opening range",), eng.atr, 300)
        return None


class ClosingAuction:
    """Video 9, paper only. Small premium, bought just before the auction in the direction of the
    last half hour, sold before F&O closes. Never trades an expiring index contract, because those
    now stop at 3:30 PM and settle on the 3:00 to 3:30 PM average."""

    name = "closing_auction"

    def __init__(self) -> None:
        self._done: date | None = None

    def on_close(self, c: ClosedCandle, eng: TimeframeEngine, lv: DayLevels) -> Idea | None:
        d = ist_date(c.start)
        h = hours_for(d)
        if h.fno_close <= h.cash_close or self._done == d or not eng.atr:
            return None
        if not (h.cash_close - 420 < c.end <= h.cash_close - 60):
            return None
        half = [k for k in lv.minutes if k.end > h.cash_close - 1800]
        if len(half) < 10:
            return None
        move = half[-1].close - half[0].open
        if abs(move) < 1.0 * eng.atr:
            return None
        self._done = d
        side = Side.LONG if move > 0 else Side.SHORT
        return _idea(c, side, self.name, c.close, c.close - side * 2 * eng.atr, 4.0,
                     (f"last half hour moved {move:+.0f} points into the auction",), eng.atr, 240,
                     paper_only=True, tags={"max_outlay": 1500.0, "exit_at": h.fno_close - 60, "cheap": True})


class Scalp:
    """Futures scalping, repaired. The signal comes from 3-minute rejections like video 6, but
    the stop is never tighter than one 5-minute average range and the target has to be worth
    at least four times the round-trip cost, or the trade is dropped."""

    name = "scalp"

    def __init__(self, reward: float = 1.5):
        self.inner = FailedBreakout(reward)

    def on_close(self, c, eng3: TimeframeEngine, eng5: TimeframeEngine, lv: DayLevels, flow=None) -> Idea | None:
        idea = self.inner.on_close(c, eng3, lv, flow)
        if idea is None or not eng5.atr:
            return None
        if eng5.signal and eng5.signal.trend == ("down" if idea.side > 0 else "up"):
            return None
        floor = max(idea.risk, eng5.atr)
        idea.stop = idea.entry - idea.side * floor
        idea.target = idea.entry + idea.side * self.inner.reward * floor
        idea.strategy = self.name
        idea.tags["min_reward_over_cost"] = 4.0
        idea.expires = c.end + 180
        return idea
