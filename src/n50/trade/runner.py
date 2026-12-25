"""Joins one symbol's signals to the desk. Backtest, demo, paper and live all go through here."""
from __future__ import annotations

from ..market.model import ClosedCandle, Tick
from ..signals.idea import Idea
from ..signals.pipeline import SymbolPipeline
from .desk import Desk


class Runner:
    def __init__(self, pipe: SymbolPipeline, desk: Desk):
        self.pipe, self.desk = pipe, desk
        self._seen = 0

    def minute(self, c: ClosedCandle) -> list[Idea]:
        # The desk sees this minute before the signals do, so a signal can only act on the next one.
        self.desk.on_minute(c.symbol, c.open, c.high, c.low, c.close, c.start, c.end)
        return self._after(self.pipe.minute(c), c.end)

    def tick(self, t: Tick) -> list[Idea]:
        self.desk.on_tick(t.symbol, t.price, t.ts)
        return self._after(self.pipe.tick(t), t.ts)

    def clock(self, now: float) -> list[Idea]:
        return self._after(self.pipe.clock(now), now)

    def _after(self, ideas: list[Idea], now: float) -> list[Idea]:
        five = self.pipe.engines["5m"]
        if five.candles and five.candles[-1].end != self._seen:
            self._seen = five.candles[-1].end
            if five.shift is not None:
                self.desk.request_exit(self.pipe.symbol, five.shift.opposite, "structure broke against the trade", "mtf")
        for i in ideas:
            self.desk.submit(i, now)
        return ideas
