"""Footprint: volume bought and sold at each price (videos 6 and 12).

Quality depends on the source and is always shown:
  "broker ticks"  every update carries the last quantity, the day's volume and the best quotes
                  (Upstox websocket)
  "estimate"      volume between two Groww quote polls, signed by where price traded
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ..market.model import ClosedCandle, Side


@dataclass(slots=True)
class FootprintBar:
    start: int
    end: int
    cells: dict[float, list[float]] = field(default_factory=dict)  # price -> [sold at bid, bought at ask]
    biggest_buy: tuple[float, float] = (0.0, 0.0)   # quantity, price
    biggest_sell: tuple[float, float] = (0.0, 0.0)
    high: float = float("-inf")
    low: float = float("inf")

    @property
    def bought(self) -> float:
        return sum(c[1] for c in self.cells.values())

    @property
    def sold(self) -> float:
        return sum(c[0] for c in self.cells.values())

    @property
    def delta(self) -> float:
        return self.bought - self.sold


class Footprint:
    def __init__(self, tick_group: float = 2.0, seconds: int = 180, keep: int = 140, quality: str = "estimate"):
        self.group = tick_group
        self.seconds = seconds
        self.quality = quality
        self.bars: deque[FootprintBar] = deque(maxlen=keep)
        self._last_total: float | None = None
        self._last_price: float | None = None
        self._last_side = 0
        self._quote: tuple[float | None, float | None] = (None, None)

    def update(self, ts: float, price: float, volume_total: float | None = None, qty: float | None = None,
               bid: float | None = None, ask: float | None = None) -> None:
        vol = qty or 0.0
        if volume_total is not None:
            vol = max(0.0, volume_total - self._last_total) if self._last_total is not None else 0.0
            self._last_total = volume_total
        # The quote before this trade decides who was aggressive; without one, use the price change.
        b, a = self._quote
        if a and price >= a:
            side = 1
        elif b and price <= b:
            side = -1
        elif self._last_price is None or price == self._last_price:
            side = self._last_side
        else:
            side = 1 if price > self._last_price else -1
        self._quote, self._last_price, self._last_side = (bid, ask), price, side
        if vol <= 0:
            return
        start = int(ts // self.seconds * self.seconds)
        if not self.bars or self.bars[-1].start != start:
            self.bars.append(FootprintBar(start, start + self.seconds))
        bar = self.bars[-1]
        bar.high, bar.low = max(bar.high, price), min(bar.low, price)
        cell = bar.cells.setdefault(round(price / self.group) * self.group, [0.0, 0.0])
        if side >= 0:
            cell[1] += vol
            if vol > bar.biggest_buy[0]:
                bar.biggest_buy = (vol, price)
        if side < 0:
            cell[0] += vol
            if vol > bar.biggest_sell[0]:
                bar.biggest_sell = (vol, price)

    def _baseline(self, before: int) -> float:
        v = sorted(b.bought + b.sold for b in self.bars if b.end <= before)
        return v[len(v) // 2] if len(v) >= 10 else 0.0

    def trapped(self, c: ClosedCandle, side: Side) -> bool | None:
        """Did the heavy side trade at the extreme and lose? side is who got trapped.

        None means there is not enough data to say, and the caller must not treat it as a yes.
        """
        bars = [b for b in self.bars if b.start >= c.start and b.end <= c.end]
        base = self._baseline(c.start)
        if not bars or not base or c.range <= 0:
            return None
        bought, sold = sum(b.bought for b in bars), sum(b.sold for b in bars)
        zone = c.high - 0.35 * c.range if side > 0 else c.low + 0.35 * c.range
        i = 1 if side > 0 else 0
        heavy = sum(cell[i] for b in bars for p, cell in b.cells.items() if (p >= zone if side > 0 else p <= zone))
        busy = (bought + sold) >= 1.3 * base * len(bars)
        side_total = bought if side > 0 else sold
        return bool(busy and side_total >= 0.4 * (bought + sold) and heavy >= 0.35 * side_total)

    def big_trades(self, n: int = 12) -> list[dict]:
        out = []
        for b in self.bars:
            for s, (q, p) in (("buy", b.biggest_buy), ("sell", b.biggest_sell)):
                if q:
                    out.append(dict(side=s, qty=q, price=p, at=b.start))
        return sorted(out, key=lambda x: -x["qty"])[:n]
