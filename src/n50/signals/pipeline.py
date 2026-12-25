"""Everything that happens to one symbol, for live ticks and for history alike."""
from __future__ import annotations

from ..market.candles import CandleBuilder
from ..market.model import TIMEFRAMES, ClosedCandle, Tick
from .confirm import Confirmation
from .idea import Idea
from .setups import ClosingAuction, DayLevels, FailedBreakout, OpeningRange, Scalp, ValueAreaBreak
from .timeframe import ProvisionalView, TimeframeEngine, TimeframeSignal

ALL_STRATEGIES = ("mtf", "failed_breakout", "value_area_break", "opening_range", "scalp", "closing_auction")


class SymbolPipeline:
    def __init__(self, symbol: str, segment: str = "CASH", strategies: tuple[str, ...] = ALL_STRATEGIES,
                 min_ratio: float = 2.0, flow=None, rewards: dict[str, float] | None = None):
        self.symbol = symbol
        self.builder = CandleBuilder(symbol, segment)
        self.engines = {t.label: TimeframeEngine(symbol, t.label) for t in TIMEFRAMES}
        self.levels = DayLevels()
        self.confirm = Confirmation(self.engines, min_ratio)
        self.on = set(strategies)
        self.flow = flow
        w = rewards or {}
        self.fb, self.va = FailedBreakout(w.get("failed_breakout", 2.0)), ValueAreaBreak(w.get("value_area_break", 2.0))
        self.orb, self.scalp = OpeningRange(w.get("opening_range", 2.0)), Scalp(w.get("scalp", 1.5))
        self.cas = ClosingAuction()
        self.last_price: float | None = None
        self.last_ts: float = 0.0

    def tick(self, t: Tick) -> list[Idea]:
        self.last_price, self.last_ts = t.price, t.ts
        return self._closed(self.builder.on_tick(t))

    def minute(self, c: ClosedCandle) -> list[Idea]:
        self.last_price, self.last_ts = c.close, c.end
        return self._closed(self.builder.on_minute(c))

    def clock(self, now: float) -> list[Idea]:
        return self._closed(self.builder.on_clock(now))

    def _closed(self, closed: list[ClosedCandle]) -> list[Idea]:
        ideas: list[Idea] = []
        # Update every engine first, so that no strategy sees a mix of old and new candles.
        for c in closed:
            self.engines[c.tf].on_close(c)
            if c.tf == "1m":
                self.levels.on_minute(c)
        for c in sorted(closed, key=lambda k: -self.engines[k.tf].minutes if k.tf[-1] in "mh" else 1):
            if "mtf" in self.on:
                ideas += self.confirm.on_close(c)
            e = self.engines[c.tf]
            if not e.usable(c):
                continue
            new = []
            if c.tf == "5m":
                if "failed_breakout" in self.on:
                    new.append(self.fb.on_close(c, e, self.levels, self.flow))
                if "value_area_break" in self.on:
                    new.append(self.va.on_close(c, e, self.levels))
                if "opening_range" in self.on:
                    new.append(self.orb.on_close(c, e, self.levels))
                if "closing_auction" in self.on:
                    new.append(self.cas.on_close(c, e, self.levels))
            elif c.tf == "3m" and "scalp" in self.on:
                new.append(self.scalp.on_close(c, e, self.engines["5m"], self.levels, self.flow))
            ideas += [i for i in new if i]
        return ideas

    def signals(self) -> dict[str, TimeframeSignal]:
        return {k: e.signal for k, e in self.engines.items() if e.signal}

    def previews(self) -> dict[str, ProvisionalView]:
        return {k: self.engines[k].preview(r) for k, r in self.builder.running.items()}
