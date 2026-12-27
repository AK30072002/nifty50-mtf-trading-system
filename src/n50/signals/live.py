"""Setups that act on live prices and volume.

day_trend    NIFTY option on a day that is already trending. One trade a day, wide stop, held to the target or 3:20 PM
momentum     NIFTY option when the last hour went one way, or price has left its range with the 50 stocks behind it.
             Acts inside the forming candle, wide target, no early exit
order_flow   NIFTY option, when the orders in the 50 stocks and the other live evidence point the same way
stock_block  option on one of the top three stocks on either side, when price leaves the zone where a
             burst of large orders traded (videos 17 and 19)

day_trend has 13 years of history behind it, on finished candles; live it now acts inside the forming one. The other three are on
trial in the live market. order_flow and stock_block also say when the reason for a trade has gone, because videos 17
and 19 exit when momentum fades, not only at the target.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date

from ..context.odds import EVIDENCE, LiveOdds
from ..context.tape import FlowBoard, Tape
from ..market.clock import hours_for, ist_date
from ..market.model import ClosedCandle, Side
from ..trade.value import push_from
from .idea import Idea
from .pace import Pace
from .steps import NAMES as STEPS

LIVE = (*STEPS, "momentum", "order_flow", "stock_block")
OWN_RULES = ("day_trend", *LIVE)     # these bring their own confirmation


class DayTrend:
    """Momentum, taken only where it survives its costs.

    On NIFTY from 2011 to 2023 price moved 0.36 average 5-minute ranges our way per trade (0.29 in 2017-2023). That is a
    small push, 51.5 to 48.5 over one range, so it pays only when the option is cheap for the movement expected.
    The desk checks that and picks the contract.
    """

    name = "day_trend"
    CHANCE = 0.515            # of one range our way before one range against; from 2017-2023, the weaker years

    def __init__(self, stop: float = 2.0, target: float = 6.0, need: float = 0.08):
        """stop and target in average 5-minute ranges. need: net move since the open as a share of all the ground covered."""
        self.stop, self.target, self.need = stop, target, need
        self.traded: date | None = None
        self._seen = 0.0
        self._offered: date | None = None

    def look(self, now: float, price: float, atr5: float | None, over_vwap: float | None, trends: tuple[str | None, ...],
             today: list[ClosedCandle], closed: int | None = None) -> Idea | None:
        """Called every second until the day's trade is taken. Live it may answer once a minute, inside the forming candle. The test on old minutes
        gives the end of the latest finished 5-minute candle and gets one answer for each."""
        d = ist_date(now)
        o = hours_for(d).open
        at = now if closed is None else closed
        if self.traded == d or not atr5 or over_vwap is None or not today or not o + 2100 <= at <= o + 18000:
            return None
        if at == self._seen or (now - closed > 60 if closed is not None else 0 <= now - self._seen < 60):
            return None
        self._seen = at
        side = Side.LONG if over_vwap > 0 else Side.SHORT
        way, other = ("up", "down") if side > 0 else ("down", "up")
        if abs(over_vwap) < 0.15 * atr5 or trends.count(way) < 2 or other in trends:
            return None
        last = today[-1].close if closed is not None else price
        path = sum(abs(b.close - a.close) for a, b in zip(today, today[1:])) + abs(last - today[-1].close)
        moved = last - today[0].open
        if not path or abs(moved) / path < self.need:
            return None
        first, self._offered = self._offered != d, d      # the scoreboard counts one result a day
        return Idea("NIFTY", side, self.name, price, price - side * self.stop * atr5, price + side * self.target * atr5, int(now), int(now) + 60,
                    (f"price is {'above' if side > 0 else 'below'} VWAP and the 5m, 15m and 1h trends agree",
                     f"NIFTY has moved {moved:+,.0f} points since the open, {abs(moved) / path:.0%} of all the ground it covered"),
                    atr5, needs_touch=False, tags={"push": push_from(self.CHANCE, atr5), "first": first})


class Momentum:
    """NIFTY runs fast when it runs. This goes with it, on the live price, at most once a day for each of the two ways it can start.

    moving   the last hour went one way more than chance usually does. 1,250 days from 2011 to 2023: +8 to +16 points a trade before costs,
             25% to 30% won. Leaving early, or protecting small gains, took most of that away, so it stays until the stop, the target or 3:20 PM.
    fast     price has left the range and stays outside. On its own that was worth little, so orders in the 50 stocks must be behind it.
    """

    name = "momentum"
    CHANCE = 0.515

    def __init__(self, stop: float = 1.2, target: float = 6.0):
        self.stop, self.target = stop, target          # average 5-minute ranges
        self.done: set[tuple[date, str]] = set()
        self._tried = 0.0

    def look(self, now: float, price: float, atr5: float | None, over_vwap: float | None, q: Pace | None, odds: LiveOdds) -> Idea | None:
        d = ist_date(now)
        if q is None or not q.side or not atr5 or (d, q.state) in self.done or not 1800 <= now - hours_for(d).open <= 18000 or 0 <= now - self._tried < 60:
            return None
        side = Side(q.side)
        if q.lined_up != side or over_vwap is None or side * over_vwap <= 0 or -side in (odds.now["stocks"], odds.now["futures"]):
            return None
        risk = self.stop * atr5
        if q.state == "fast":
            risk = max(risk, (abs(q.out) + 0.3) * atr5)                      # behind the edge that price broke
            if q.since < 2 or risk > 2 * atr5 or not side == odds.now["stocks"] == odds.now["breadth"]:
                return None
        self._tried = now
        why = (f"NIFTY left the range {q.low:,.0f} to {q.high:,.0f} {q.since} minutes ago and stays outside, with the 50 stocks behind it" if q.state == "fast"
               else f"{q.straight:.0%} of the last hour's ground was progress {'up' if side > 0 else 'down'}, against 13% by chance")
        return Idea("NIFTY", side, self.name, price, price - side * risk, price + side * self.target * atr5, int(now), int(now) + 60,
                    (why, f"price is {'above' if side > 0 else 'below'} VWAP, and orders are not against it"), atr5, needs_touch=False,
                    tags={"push": push_from(self.CHANCE, atr5), "way": q.state})


class OrderFlow:
    name = "order_flow"

    def __init__(self, need: int = 4, reward: float = 2.0, rest: float = 600.0):
        """need: how many of the eight pieces of evidence must point the same way, net."""
        self.need, self.reward, self.rest = need, reward, rest
        self._last: dict[Side, float] = {}

    def look(self, now: float, price: float, atr5: float | None, board: FlowBoard, odds: LiveOdds,
             swing_low: float | None = None, swing_high: float | None = None) -> Idea | None:
        lean = odds.now["stocks"]
        if not atr5 or not lean or board.covered < 0.8:
            return None
        side = Side(lean)
        if side * sum(odds.now.values()) < self.need or -side in (odds.now["futures"], odds.now["vwap"]):
            return None
        p = odds.p if side > 0 else 1 - odds.p
        if p < 0.5:
            return None     # live results so far say that this evidence points the wrong way
        if now - self._last.get(side, -1e9) < self.rest:
            return None
        self._last[side] = now
        # The stop goes behind the last swing if that is between 1 and 2 average ranges away.
        swing = swing_low if side > 0 else swing_high
        gap = side * (price - swing) + 0.1 * atr5 if swing is not None else 0.0
        risk = gap if atr5 <= gap <= 2 * atr5 else 1.2 * atr5
        names = {k: n for k, n, *_ in EVIDENCE}
        why = [f"live odds {p:.0%}: " + ", ".join(f"{names[k].lower()} x{odds.multiplier(k):.2f}" for k, v in odds.now.items() if v == side)]
        lead = sorted(board.rows, key=lambda r: -side * r.weight * r.push5)[:3]
        why.append(("buying" if side > 0 else "selling") + " led by " + ", ".join(r.symbol for r in lead))
        return Idea("NIFTY", side, self.name, price, price - side * risk, price + side * self.reward * risk, int(now), int(now) + 60,
                    tuple(why), atr5, needs_touch=False, tags={"push": push_from(p, atr5), "lasts": 3600.0})

    @staticmethod
    def faded(side: Side, odds: LiveOdds) -> bool:
        """Orders in the stocks and in the futures have both turned round."""
        return odds.now["stocks"] == odds.now["futures"] == -side


class StockBlock:
    name = "stock_block"

    def __init__(self, reward: float = 2.0, max_age: float = 2700.0):
        self.reward, self.max_age = reward, max_age
        self._used: set[tuple[str, int]] = set()

    def look(self, now: float, board: FlowBoard, atr5: dict[str, float | None], p_up: float,
             push: Callable[[float], float] = lambda size: 0.0) -> list[Idea]:
        """push gives the steady push per point that live orders have shown so far, for a stock with this average range."""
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
                                a, needs_touch=False, tags={"push": push(a), "lasts": 3600.0}))
        return out

    @staticmethod
    def faded(now: float, side: Side, t: Tape) -> bool:
        """Three minutes of clear trade the other way."""
        return side * t.lean_now(now, 3) < -0.3 and (t.busy(now, 3) or 0) >= 0.7
