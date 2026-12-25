"""Builds every timeframe at once and keeps running and closed candles apart."""
from __future__ import annotations

from .clock import bucket, in_session, ist_date
from .model import TIMEFRAMES, ClosedCandle, RunningCandle, Tick, Timeframe


class CandleBuilder:
    """Feed it ticks (live) or closed 1-minute candles (history); it returns closed candles.

    Closed candles come out smallest timeframe first, which is the order they became known.
    """

    def __init__(self, symbol: str, segment: str = "CASH", timeframes: tuple[Timeframe, ...] = TIMEFRAMES,
                 grace_seconds: float = 2.0):
        self.symbol = symbol
        self.segment = segment
        self.timeframes = timeframes
        self.grace = grace_seconds
        self.running: dict[str, RunningCandle] = {}
        self.late_ticks = 0
        self.off_session = 0
        self._last_total: float | None = None
        self._last_day = None

    # -- live ticks ---------------------------------------------------------
    def on_tick(self, t: Tick) -> list[ClosedCandle]:
        if not in_session(t.ts, self.segment):
            self.off_session += 1
            return []
        day = ist_date(t.ts)
        if day != self._last_day:
            self._last_day, self._last_total = day, None
        vol = 0.0
        if t.volume_total is not None:
            if self._last_total is not None and t.volume_total >= self._last_total:
                vol = t.volume_total - self._last_total
            self._last_total = t.volume_total
        elif t.qty is not None:
            vol = t.qty
        closed: list[ClosedCandle] = []
        for tf in self.timeframes:
            r = self.running.get(tf.label)
            if r is not None and t.ts < r.start:
                self.late_ticks += 1  # belongs to a candle that has closed; history is never rewritten
                return closed
            if r is not None and t.ts >= r.end:
                closed.append(r.freeze())
                r = None
            if r is None:
                s, e, short = bucket(t.ts, tf.minutes, tf.label, self.segment)
                self.running[tf.label] = RunningCandle(self.symbol, tf.label, s, e, t.price, t.price,
                                                       t.price, t.price, vol, t.oi, short)
            else:
                r.update(t.price, vol, t.oi)
        return closed

    def add_volume(self, volume: float) -> None:
        for r in self.running.values():
            r.volume += volume

    def on_clock(self, now: float) -> list[ClosedCandle]:
        """Close candles whose time is up even if no new tick has arrived."""
        out = []
        for tf in self.timeframes:
            r = self.running.get(tf.label)
            if r is not None and now >= r.end + self.grace:
                out.append(r.freeze())
                del self.running[tf.label]
        return out

    # -- history --------------------------------------------------------------
    def on_minute(self, c: ClosedCandle) -> list[ClosedCandle]:
        """Feed one closed 1-minute candle; higher candles close when its end reaches theirs."""
        out: list[ClosedCandle] = []
        stale: list[ClosedCandle] = []
        for tf in self.timeframes:
            if tf.minutes == 1:
                out.append(c)
                continue
            r = self.running.get(tf.label)
            if r is not None and c.start >= r.end:
                stale.append(r.freeze())  # its last minutes had no trades
                r = None
            if r is None:
                s, e, short = bucket(c.start, tf.minutes, tf.label, self.segment)
                r = RunningCandle(self.symbol, tf.label, s, e, c.open, c.high, c.low, c.close, c.volume, c.oi, short)
                self.running[tf.label] = r
            else:
                r.absorb(c)
            if c.end >= r.end:
                out.append(r.freeze())
                del self.running[tf.label]
        return stale + out
