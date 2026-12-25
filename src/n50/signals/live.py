"""Setups that act on live volume, not on finished candles.

order_flow   NIFTY option, when the live odds lean far enough and the orders in the 50 stocks agree
stock_block  option on one of the top three stocks on either side, when price leaves the zone where a
             burst of large orders traded (videos 17 and 19)

Both also say when the reason for a trade has gone, because videos 17 and 19 exit when momentum fades,
not only at the target.
"""
from __future__ import annotations

from ..context.odds import EVIDENCE, LiveOdds, reach_target
from ..context.tape import FlowBoard, Tape
from ..market.model import Side
from .idea import Idea

LIVE = ("order_flow", "stock_block")


class OrderFlow:
    name = "order_flow"

    def __init__(self, need: float = 0.58, reward: float = 2.0, rest: float = 600.0):
        self.need, self.reward, self.rest = need, reward, rest
        self._last: dict[Side, float] = {}

    def look(self, now: float, price: float, atr5: float | None, board: FlowBoard, odds: LiveOdds,
             swing_low: float | None = None, swing_high: float | None = None) -> Idea | None:
        side = Side.LONG if odds.p >= 0.5 else Side.SHORT
        p = odds.p if side > 0 else 1 - odds.p
        if not atr5 or p < self.need or odds.now["stocks"] != side or board.covered < 0.8:
            return None
        if now - self._last.get(side, -1e9) < self.rest:
            return None
        self._last[side] = now
        # The stop goes behind the last swing if that is between 1 and 2 average ranges away.
        swing = swing_low if side > 0 else swing_high
        gap = side * (price - swing) + 0.1 * atr5 if swing is not None else 0.0
        risk = gap if atr5 <= gap <= 2 * atr5 else 1.2 * atr5
        names = {k: n for k, n, _ in EVIDENCE}
        why = [f"live odds {p:.0%}: " + ", ".join(f"{names[k].lower()} x{odds.multiplier(k):.2f}" for k, v in odds.now.items() if v == side)]
        lead = sorted(board.rows, key=lambda r: -side * r.weight * r.push5)[:3]
        why.append(("buying" if side > 0 else "selling") + " led by " + ", ".join(r.symbol for r in lead))
        return Idea("NIFTY", side, self.name, price, price - side * risk, price + side * self.reward * risk, int(now), int(now) + 60,
                    tuple(why), atr5, needs_touch=False,
                    tags={"p_win": reach_target(odds.p, int(side), atr5, self.reward * risk, risk)})

    @staticmethod
    def faded(side: Side, odds: LiveOdds) -> bool:
        return (odds.p if side > 0 else 1 - odds.p) < 0.46


class StockBlock:
    name = "stock_block"

    def __init__(self, reward: float = 2.0, max_age: float = 2700.0):
        self.reward, self.max_age = reward, max_age
        self._used: set[tuple[str, int]] = set()

    def look(self, now: float, board: FlowBoard, atr5: dict[str, float | None], p_up: float) -> list[Idea]:
        out = []
        for side in Side:
            if side * (p_up - 0.5) < -0.05:
                continue  # the whole market is leaning the other way
            for r in board.top(side, 3):
                b, a, t = r.block, atr5.get(r.symbol), board.tapes[r.symbol]
                if b is None or b.side is not side or not a or now - b.made > self.max_age or (r.symbol, b.made) in self._used:
                    continue
                edge = b.high if side > 0 else b.low
                away = side * (r.price - edge)
                if not 0 < away <= 0.6 * a:
                    continue  # still inside the zone, or already gone
                if r.vwap is not None and side * (r.price - r.vwap) <= 0:
                    continue
                if side * r.push5 < 0.1 or side * t.lean_now(now) < 0.1:
                    continue
                stop = (b.low if side > 0 else b.high) - side * 0.1 * a
                risk = max(side * (r.price - stop), a)
                if risk > 3 * a:
                    continue
                self._used.add((r.symbol, b.made))
                out.append(Idea(r.symbol, side, self.name, r.price, r.price - side * risk, r.price + side * self.reward * risk, int(now),
                                int(now) + 60, (f"no. {[x.symbol for x in board.top(side, 3)].index(r.symbol) + 1} for {'buying' if side > 0 else 'selling'} among 50 stocks",
                                                f"{b.times:.1f} times the usual trade between {b.low:,.2f} and {b.high:,.2f}, then price moved {'above' if side > 0 else 'below'} it"),
                                a, needs_touch=False))
        return out

    @staticmethod
    def faded(now: float, side: Side, t: Tape) -> bool:
        """Three minutes of clear trade the other way."""
        return side * t.lean_now(now, 3) < -0.3 and (t.busy(now, 3) or 0) >= 0.7
