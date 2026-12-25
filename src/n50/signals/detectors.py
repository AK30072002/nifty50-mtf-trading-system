"""Price patterns from the reference videos. Every function accepts closed candles only."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ..market.model import ClosedCandle, Side, require_closed


@dataclass(frozen=True, slots=True)
class Sweep:
    side: Side       # direction the sweep points to
    extreme: float   # tip of the wick; the stop goes beyond it
    swept: float     # level that was taken
    target: float    # the side whose liquidity has not been taken
    at: int


@dataclass(frozen=True, slots=True)
class Gap:
    side: Side
    lo: float
    hi: float
    at: int


@dataclass(frozen=True, slots=True)
class OrderBlock:
    side: Side
    lo: float
    hi: float
    edge: float  # entry line
    at: int


def sweep(prev: ClosedCandle, cur: ClosedCandle) -> Sweep | None:
    """Video 4: take the previous candle's high or low, then close back inside its range."""
    require_closed(prev), require_closed(cur)
    inside = prev.low < cur.close < prev.high
    if not inside:
        return None
    took_low, took_high = cur.low < prev.low, cur.high > prev.high
    if took_low and not took_high:
        return Sweep(Side.LONG, cur.low, prev.low, prev.high, cur.end)
    if took_high and not took_low:
        return Sweep(Side.SHORT, cur.high, prev.high, prev.low, cur.end)
    return None


def fair_value_gap(a: ClosedCandle, b: ClosedCandle, c: ClosedCandle, min_size: float = 0.0) -> Gap | None:
    """Three candles whose first and third do not overlap."""
    require_closed(a), require_closed(b), require_closed(c)
    if c.low - a.high > min_size and b.bullish:
        return Gap(Side.LONG, a.high, c.low, c.end)
    if a.low - c.high > min_size and b.bearish:
        return Gap(Side.SHORT, c.high, a.low, c.end)
    return None


def gap_failed(gap: Gap, c: ClosedCandle) -> bool:
    """Video 18: a wick through the gap is not enough; the body has to close beyond it."""
    require_closed(c)
    return c.close < gap.lo if gap.side is Side.LONG else c.close > gap.hi


def order_block(candles: Sequence[ClosedCandle], atr: float, lookback: int = 6) -> OrderBlock | None:
    """Last opposite candle before a move that closes beyond it with real displacement."""
    if len(candles) < 3 or atr <= 0:
        return None
    cur = require_closed(candles[-1])
    if cur.bullish:
        side = Side.LONG
    elif cur.bearish:
        side = Side.SHORT
    else:
        return None
    for i in range(len(candles) - 2, max(-1, len(candles) - 2 - lookback), -1):
        c = require_closed(candles[i])
        if side is Side.LONG and c.bearish:
            prior_break = any(k.close > c.high for k in candles[i + 1:-1])
            if cur.close > c.high and not prior_break and cur.close - min(k.low for k in candles[i:]) >= atr:
                return OrderBlock(side, c.low, c.high, c.open, cur.end)
            return None
        if side is Side.SHORT and c.bullish:
            prior_break = any(k.close < c.low for k in candles[i + 1:-1])
            if cur.close < c.low and not prior_break and max(k.high for k in candles[i:]) - cur.close >= atr:
                return OrderBlock(side, c.low, c.high, c.open, cur.end)
            return None
    return None


def pivot(candles: Sequence[ClosedCandle], k: int = 2) -> tuple[float | None, float | None]:
    """Swing high and low centred k candles back. Known only now, after k closes to its right."""
    n = 2 * k + 1
    if len(candles) < n:
        return None, None
    w = candles[-n:]
    mid = w[k]
    others = [w[i] for i in range(n) if i != k]
    hi = mid.high if all(mid.high > o.high for o in others) else None
    lo = mid.low if all(mid.low < o.low for o in others) else None
    return hi, lo


def shares(c: ClosedCandle) -> tuple[float, float, float]:
    """Video 5: body, upper wick and lower wick as shares of the full range."""
    require_closed(c)
    r = c.range
    if r <= 0:
        return 0.0, 0.0, 0.0
    top, bot = max(c.open, c.close), min(c.open, c.close)
    return (top - bot) / r, (c.high - top) / r, (bot - c.low) / r


def shape(prev: ClosedCandle | None, c: ClosedCandle) -> str | None:
    body, up, low = shares(c)
    if c.range <= 0:
        return None
    if prev is not None:
        if prev.bearish and c.bullish and c.open <= prev.close and c.close >= prev.open:
            return "bullish engulfing"
        if prev.bullish and c.bearish and c.open >= prev.close and c.close <= prev.open:
            return "bearish engulfing"
    if body <= 0.10:
        return "doji"
    if low >= 0.60 and up <= 0.15 and body <= 0.35:
        return "hammer"
    if up >= 0.60 and low <= 0.15 and body <= 0.35:
        return "inverted hammer"
    return None


@dataclass(frozen=True, slots=True)
class ValueArea:
    poc: float
    high: float
    low: float


def value_area(candles: Sequence[ClosedCandle], bins: int = 60, share: float = 0.70) -> ValueArea | None:
    """Volume by price for one day; the 70% zone around the busiest price (video 12)."""
    if not candles:
        return None
    lo, hi = min(c.low for c in candles), max(c.high for c in candles)
    if hi <= lo:
        return None
    step = (hi - lo) / bins
    vol = [0.0] * bins
    for c in candles:
        require_closed(c)
        a = min(bins - 1, int((c.low - lo) / step))
        b = min(bins - 1, int((c.high - lo) / step))
        w = (c.volume or 1.0) / (b - a + 1)  # the index has no volume, so time at price stands in
        for i in range(a, b + 1):
            vol[i] += w
    total = sum(vol)
    poc = max(range(bins), key=vol.__getitem__)
    a = b = poc
    acc = vol[poc]
    while acc < share * total and (a > 0 or b < bins - 1):
        left = vol[a - 1] if a > 0 else -1.0
        right = vol[b + 1] if b < bins - 1 else -1.0
        if right >= left:
            b += 1
            acc += vol[b]
        else:
            a -= 1
            acc += vol[a]
    return ValueArea(lo + (poc + 0.5) * step, lo + (b + 1) * step, lo + a * step)
