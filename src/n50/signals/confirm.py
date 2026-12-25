"""Small timeframes confirm large ones (videos 4 and 18).

1. Direction   daily and 4-hour must not point the other way
2. Setup       a 1-hour candle, or a 30-minute one, sweeps and closes back inside
3. Confirm     15-minute (or 10-minute) sweep, then a body close through the opposing gap or swing
4. Trigger     5-minute order block or gap in the trade direction gives the entry line
5. Final check the latest closed 3-minute and 1-minute candles agree when price reaches the line
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..market.model import ClosedCandle, Side
from .idea import Idea
from .timeframe import TimeframeEngine

M15 = 15 * 60


@dataclass(slots=True)
class Pending:
    side: Side
    setup_tf: str
    target: float
    extreme: float
    since: int            # start of the setup candle
    deadline: int
    stage: str = "setup"  # setup, confirmed
    swept: bool = False
    leg_extreme: float = 0.0
    log: list[str] = field(default_factory=list)


class Confirmation:
    name = "mtf"

    def __init__(self, engines: dict[str, TimeframeEngine], min_ratio: float = 2.0,
                 confirm_window: int = 12, trigger_window: int = 4, buffer_atr: float = 0.10):
        self.e = engines
        self.min_ratio = min_ratio
        self.confirm_window = confirm_window
        self.trigger_window = trigger_window
        self.buffer = buffer_atr
        self.pending: dict[Side, Pending] = {}
        self.cancelled: list[str] = []

    def direction_allows(self, side: Side) -> bool:
        against = "down" if side > 0 else "up"
        for tf in ("1D", "4h"):
            s = self.e[tf].signal
            if s is not None and s.trend == against:
                return False
        return True

    def final_check(self, side: Side) -> bool:
        for tf in ("3m", "1m"):
            cs = self.e[tf].candles
            if not cs or side * (cs[-1].close - cs[-1].open) <= 0:
                return False
        return True

    def stage(self) -> list[dict]:
        return [dict(side=p.side.name, stage=p.stage, setup=p.setup_tf, target=p.target,
                     deadline=p.deadline, log=list(p.log)) for p in self.pending.values()]

    def on_close(self, c: ClosedCandle) -> list[Idea]:
        """Call after the engine for c.tf has processed c."""
        ideas: list[Idea] = []
        eng = self.e[c.tf]
        if c.tf == "1m":
            self._cancel(c)
        elif c.tf in ("1h", "30m") and eng.usable(c):
            sw = eng.last_sweep
            if sw and sw.at == c.end and self.direction_allows(sw.side):
                held = self.pending.get(sw.side)
                if held is None or c.tf == "1h" or held.setup_tf == "30m":
                    p = Pending(sw.side, c.tf, sw.target, sw.extreme, c.start,
                                c.end + self.confirm_window * M15, leg_extreme=sw.extreme)
                    p.log.append(f"{c.tf} swept {sw.swept:.2f} and closed back inside; target {sw.target:.2f}")
                    p.swept = self._sweep_inside(sw.side, c.start)
                    self.pending[sw.side] = p
        elif c.tf in ("15m", "10m") and eng.usable(c):
            for p in self.pending.values():
                if p.stage != "setup":
                    continue
                sw = eng.last_sweep
                if sw and sw.at == c.end and sw.side is p.side:
                    p.swept = True
                    p.log.append(f"{c.tf} sweep confirmed")
                if p.swept and (eng.failed is p.side.opposite or eng.shift is p.side):
                    p.stage = "confirmed"
                    p.deadline = c.end + self.trigger_window * M15
                    p.log.append(f"{c.tf} body closed through the opposing {'gap' if eng.failed else 'swing'}")
        elif c.tf == "5m" and eng.usable(c):
            for side in list(self.pending):
                p = self.pending[side]
                if p.stage != "confirmed":
                    continue
                edge, why = None, ""
                b, g = eng.last_block, eng.last_gap
                if b and b.at == c.end and b.side is side:
                    edge, why = b.edge, "5m order block"
                elif g and g.at == c.end and g.side is side:
                    edge, why = (g.hi if side > 0 else g.lo), "5m fair value gap"
                if edge is None:
                    continue
                recent = [k for k in eng.candles if k.end > c.end - 4 * M15]
                leg = min(k.low for k in recent) if side > 0 else max(k.high for k in recent)
                stop = leg - side * self.buffer * eng.atr
                idea = Idea(c.symbol, side, self.name, edge, stop, p.target, c.end, p.deadline,
                            tuple(p.log) + (why,), eng.atr)
                if side * (edge - stop) > 0 and side * (p.target - edge) > 0 and idea.ratio >= self.min_ratio:
                    ideas.append(idea)
                    del self.pending[side]
                else:
                    p.log.append(f"{why} skipped: reward-to-risk {idea.ratio:.2f}")
        return ideas

    def _sweep_inside(self, side: Side, since: int) -> bool:
        return any((sw := self.e[tf].last_sweep) and sw.side is side and sw.at > since for tf in ("15m", "10m"))

    def _cancel(self, c: ClosedCandle) -> None:
        for side in list(self.pending):
            p = self.pending[side]
            why = None
            if c.end > p.deadline:
                why = "time ran out"
            elif side * ((c.low if side > 0 else c.high) - p.extreme) < 0:
                why = "price broke the sweep"
            elif side * ((c.high if side > 0 else c.low) - p.target) >= 0:
                why = "target reached before entry"
            if why:
                self.cancelled.append(f"{p.setup_tf} {side.name.lower()}: {why}")
                del self.cancelled[:-20]
                del self.pending[side]
