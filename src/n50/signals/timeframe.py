"""One engine per symbol and timeframe. Each publishes its own signal, whatever the others say."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

from ..market.model import TF, ClosedCandle, RunningCandle, Side, require_closed
from . import detectors as d

MAX_AGE = 12  # candles a setup stays alive without being confirmed or cancelled


@dataclass(frozen=True, slots=True)
class TimeframeSignal:
    """Official output of a timeframe. Built from closed candles only and never edited."""

    symbol: str
    tf: str
    trend: str                       # up, down, sideways
    status: str                      # none, confirmed, invalidated, expired
    side: Side | None
    entry: tuple[float, float] | None
    stop: float | None
    target: float | None
    support: float | None
    resistance: float | None
    confidence: float | None         # measured hit rate; None means not yet calibrated
    reasons: tuple[str, ...]
    close: float
    atr: float
    candle_start: int
    asof: int


@dataclass(frozen=True, slots=True)
class ProvisionalView:
    """What a running candle looks like right now. For display; no trading code accepts it."""

    symbol: str
    tf: str
    trend: str
    status: str                      # none or provisional
    side: Side | None
    reasons: tuple[str, ...]
    close: float
    candle_start: int
    candle_end: int


class TimeframeEngine:
    def __init__(self, symbol: str, tf: str, keep: int = 160):
        self.symbol, self.tf = symbol, tf
        self.minutes = TF[tf].minutes
        self.candles: deque[ClosedCandle] = deque(maxlen=keep)
        self.ema_fast = self.ema_slow = None
        self.atr = 0.0
        self.count = 0
        self.swing_high: float | None = None
        self.swing_low: float | None = None
        self.gaps: list[d.Gap] = []          # still valid
        self.last_sweep: d.Sweep | None = None
        self.last_block: d.OrderBlock | None = None
        self.last_gap: d.Gap | None = None
        self.shift: Side | None = None       # structure shift on the latest candle
        self.failed: Side | None = None      # gap that failed on the latest candle, by its side
        self.signal: TimeframeSignal | None = None
        self._age = 0

    # -- closed candles -------------------------------------------------------
    def usable(self, c: ClosedCandle) -> bool:
        """Session-end stubs of half length or less are kept out of pattern logic."""
        return not (c.short and self.minutes and (c.end - c.start) <= self.minutes * 30)

    def on_close(self, c: ClosedCandle) -> TimeframeSignal:
        require_closed(c)
        if not self.usable(c):
            if self.signal is None:
                self.signal = self._blank(c)
            return self.signal
        prev = self.candles[-1] if self.candles else None
        tr = c.range if prev is None else max(c.high, prev.close) - min(c.low, prev.close)
        self.count += 1
        n = min(self.count, 14)
        self.atr += (tr - self.atr) / n
        self.ema_fast = c.close if self.ema_fast is None else self.ema_fast + (c.close - self.ema_fast) * 2 / 21
        self.ema_slow = c.close if self.ema_slow is None else self.ema_slow + (c.close - self.ema_slow) * 2 / 51

        prev_high, prev_low = self.swing_high, self.swing_low
        self.candles.append(c)
        w = list(self.candles)[-9:]
        reasons: list[str] = []

        self.failed = None
        alive = []
        for g in self.gaps:
            if d.gap_failed(g, c):
                self.failed = g.side
                reasons.append(f"{'bullish' if g.side > 0 else 'bearish'} gap failed on a body close")
            else:
                alive.append(g)
        self.gaps = alive[-8:]

        self.shift = None
        if prev is not None and prev_high is not None and prev.close <= prev_high < c.close:
            self.shift = Side.LONG
            reasons.append("closed above the last swing high")
        elif prev is not None and prev_low is not None and prev.close >= prev_low > c.close:
            self.shift = Side.SHORT
            reasons.append("closed below the last swing low")

        sw = d.sweep(prev, c) if prev is not None else None
        gap = d.fair_value_gap(w[-3], w[-2], c, 0.10 * self.atr) if len(w) >= 3 else None
        block = d.order_block(w, self.atr)
        if sw:
            self.last_sweep = sw
            reasons.append(f"previous {'low' if sw.side > 0 else 'high'} swept, closed back inside")
        if gap:
            self.last_gap = gap
            self.gaps.append(gap)
            reasons.append(f"{'bullish' if gap.side > 0 else 'bearish'} fair value gap")
        if block:
            self.last_block = block
            reasons.append(f"{'bullish' if block.side > 0 else 'bearish'} order block")
        sh = d.shape(prev, c)
        if sh:
            reasons.append(sh)

        hi, lo = d.pivot(w)
        if hi is not None:
            self.swing_high = hi
        if lo is not None:
            self.swing_low = lo

        self.signal = self._decide(c, sw, gap, block, tuple(reasons))
        return self.signal

    def trend(self, close: float) -> str:
        if self.count < 20 or self.ema_fast is None or self.ema_slow is None:
            return "sideways"
        if close > self.ema_fast > self.ema_slow:
            return "up"
        if close < self.ema_fast < self.ema_slow:
            return "down"
        return "sideways"

    def _blank(self, c: ClosedCandle) -> TimeframeSignal:
        return TimeframeSignal(self.symbol, self.tf, "sideways", "none", None, None, None, None, None, None,
                               None, (), c.close, self.atr, c.start, c.end)

    def _decide(self, c, sw, gap, block, reasons) -> TimeframeSignal:
        base = replace(self._blank(c), trend=self.trend(c.close), support=self.swing_low,
                       resistance=self.swing_high, reasons=reasons)
        buf = 0.10 * self.atr
        if sw:
            self._age = 0
            s = sw.side
            return replace(base, status="confirmed", side=s, entry=tuple(sorted((c.close, sw.swept))),
                           stop=sw.extreme - s * buf, target=sw.target)
        zone = block or gap
        if zone:
            self._age = 0
            s = zone.side
            recent = list(self.candles)[-6:]
            stop = (min(k.low for k in recent) if s > 0 else max(k.high for k in recent)) - s * buf
            edge = block.edge if block else (gap.hi if s > 0 else gap.lo)
            swing = self.swing_high if s > 0 else self.swing_low
            two_r = edge + s * 2 * abs(edge - stop)
            target = swing if swing is not None and s * (swing - two_r) > 0 else two_r
            return replace(base, status="confirmed", side=s, entry=(zone.lo, zone.hi), stop=stop, target=target)
        old = self.signal
        if old is not None and old.status == "confirmed":
            self._age += 1
            s = old.side
            keep = dict(side=s, entry=old.entry, stop=old.stop, target=old.target)
            if s * (c.close - old.stop) <= 0:
                return replace(base, status="invalidated", reasons=("closed beyond the stop",) + reasons, **keep)
            if s * ((c.high if s > 0 else c.low) - old.target) >= 0:
                return replace(base, status="expired", reasons=("target already reached",) + reasons, **keep)
            if self._age >= MAX_AGE:
                return replace(base, status="expired", reasons=("too old",) + reasons, **keep)
            return replace(base, status="confirmed", reasons=old.reasons, **keep)
        return base

    # -- running candles --------------------------------------------------------
    def preview(self, r: RunningCandle) -> ProvisionalView:
        """Describe the forming candle without touching any state."""
        reasons: list[str] = []
        side = None
        if self.candles:
            sw = d.sweep(self.candles[-1], r.freeze())
            if sw:
                side = sw.side
                reasons.append(f"testing the previous {'low' if side > 0 else 'high'}; needs a close")
        return ProvisionalView(self.symbol, self.tf, self.trend(r.close), "provisional" if side else "none",
                               side, tuple(reasons), r.close, r.start, r.end)
