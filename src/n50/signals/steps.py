"""The base of the system: every trade climbs down the timeframes, on candles that are still forming.

1 hour and 4 hours     trend or sideways. Trades go with the trend; sideways, only from the edge of the range back inside.
15 minutes             the setup. The ideas from the videos are looked for here.
5 minutes              the entry: price breaks the previous 5-minute candle our way, and live orders are behind it.

swing        a 15-minute setup confirmed on 5 minutes. The target is a level of the 1- or 4-hour chart and may be days away. It is closed at
             3:20 PM like everything else, unless you approve holding it overnight.
step_scalp   the 5 minutes did not confirm for a quarter of an hour, so one step down: a 5-minute setup confirmed on 1 minute. Half the risk.
pullback     while the 15 minutes run our way, a small trade against them when the 5 minutes turn. It may stand beside an open swing trade.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..market.model import ClosedCandle, Side
from .idea import Idea
from .pace import Pace

NAMES = ("swing", "step_scalp", "pullback")
GO, SOON = 900.0, 3600.0                          # seconds: when to step down, and how long a setup waits
REST = {"swing": 1800.0, "step_scalp": 900.0, "pullback": 1800.0}
SHARE = {"swing": 1.0, "step_scalp": 0.5, "pullback": 0.4}


@dataclass(slots=True)
class View:
    """One timeframe at this moment. The last candle is the one still forming."""

    c: list[ClosedCandle]
    atr: float
    trend: str
    fast: float | None
    slow: float | None
    age: float                                      # share of the forming candle that has passed
    zones: list = field(default_factory=list)       # fair value gaps and the last order block


@dataclass(frozen=True, slots=True)
class Trend:
    side: int
    why: str
    low: float                                      # range of about one trading day, without the last half hour
    high: float


@dataclass(slots=True)
class Setup:
    side: int
    edge: float                                     # the trade is wrong beyond this price
    why: list[str]
    since: float
    key: float
    moved: bool = False


@dataclass(slots=True)
class Now:
    """What the rules may look at."""

    ts: float
    price: float
    tf: dict[str, View]
    marks: list[tuple[float, str]]                  # prices that matter
    pace: Pace | None
    stocks: int                                     # +1 buying, -1 selling, 0 neither
    futures: int
    cost: float                                     # a round trip, in points of the index

    def orders(self, side: int) -> bool:
        return -side not in (self.stocks, self.futures) and side in (self.stocks, self.futures)


def view(engine, running, now: float) -> View | None:
    """From a TimeframeEngine and the candle that is forming."""
    if running is None or len(engine.candles) < 8 or not engine.atr:
        return None
    r = running.freeze()
    ema = lambda e, n: None if e is None else e + (r.close - e) * 2 / (n + 1)  # noqa: E731
    age = (now - r.start) / max(1.0, r.end - r.start)
    zones = [(g.side, g.lo, g.hi, "fair value gap") for g in engine.gaps] + ([(engine.last_block.side, engine.last_block.lo, engine.last_block.hi, "order block")] if engine.last_block else [])
    return View([*list(engine.candles)[-120:], r], engine.atr, engine.trend(r.close), ema(engine.ema_fast, 20), ema(engine.ema_slow, 50), age, zones)


def trend(n: Now) -> Trend | None:
    h1, h4, q = n.tf.get("1h"), n.tf.get("4h"), n.tf.get("15m")
    if h1 is None or h4 is None or q is None or len(q.c) < 27:
        return None
    p = [c.close for c in q.c[-25:]]
    ground = sum(abs(b - a) for a, b in zip(p, p[1:]))
    straight = (p[-1] - p[0]) / ground if ground else 0.0
    low, high = min(c.low for c in q.c[-26:-2]), max(c.high for c in q.c[-26:-2])
    side, other = {"up": 1, "down": -1}.get(h1.trend, 0), {"up": 1, "down": -1}.get(h4.trend, 0)
    both = f"1h {h1.trend}, 4h {h4.trend}"
    if not side or other == -side:
        return Trend(0, both, low, high)
    if straight * side < 0.15:
        return Trend(0, f"{both}, but the last day of trading went nowhere", low, high)
    return Trend(side, both, low, high)


def _sweep(c: list[ClosedCandle], side: int, price: float, atr: float) -> float | None:
    """A candle took out the low of the one before it and price is back above (video 4). A short wick does not count (video 18)."""
    for now, old in ((c[-1], c[-2]), (c[-2], c[-3])):
        level, tip = (old.low, now.low) if side > 0 else (old.high, now.high)
        if side * (level - tip) >= 0.15 * atr and side * (price - level) >= 0.05 * atr:
            return tip
    return None


def find(n: Now, v: View, side: int, name: str) -> tuple[float, list[str]] | None:
    """Every idea that sees a setup here for this side, and the price that would prove them wrong."""
    a, p, seen = v.atr, n.price, []
    low = lambda k: min(x.low for x in v.c[-k:]) if side > 0 else max(x.high for x in v.c[-k:])  # noqa: E731
    way = "up" if side > 0 else "down"
    tip = _sweep(v.c, side, p, a)
    if tip is not None:
        seen.append((tip, f"{name} sweep of the last {'low' if side > 0 else 'high'}"))
    for s, lo, hi, what in v.zones:
        near, far = (hi, lo) if side > 0 else (lo, hi)
        if s == side and side * (low(2) - near) <= 0.1 * a and side * (p - far) > 0 and side * (p - near) <= 0.5 * a:
            seen.append((far - side * 0.1 * a, f"{name} back in its {what}"))
            break
    if v.trend == way and v.fast and v.slow and side * (low(2) - v.fast) <= 0.1 * a and side * (p - v.slow) > 0 and side * (p - v.fast) <= 0.6 * a:
        seen.append((v.slow - side * 0.2 * a, f"{name} pullback to its average"))
    at = [(abs(low(2) - x), x, t) for x, t in n.marks if side * (p - x) > 0 and abs(low(2) - x) <= 0.25 * a and side * (p - x) <= 0.8 * a]
    if at:
        _, x, t = min(at)
        seen.append((min(low(3), x - 0.2 * a) if side > 0 else max(low(3), x + 0.2 * a), f"holds at {t}"))
    q = n.pace
    if q and q.state == "fast" and q.runs(side) and q.since >= 2:
        seen.append(((q.high if side > 0 else q.low) - side * 0.3 * a, "left its range and stays outside"))
    ok = [(e, t) for e, t in seen if 0 < side * (p - e) <= 2.5 * a]
    if not ok:
        return None
    edges = sorted((side * (p - e), e) for e, _ in ok)
    return edges[len(edges) // 2][1], [t for _, t in ok]


def confirmed(n: Now, v: View, side: int) -> bool:
    """The forming candle breaks the one before it our way and stands near its own end, and live orders are behind it."""
    c, old = v.c[-1], v.c[-2]
    size = c.high - c.low
    return (size > 0 and v.age >= 0.15 and side * (n.price - (old.high if side > 0 else old.low)) > 0 and side * (c.close - c.open) > 0
            and side * (n.price - (c.high + c.low) / 2) >= 0.1 * size and n.orders(side))


def levels(n: Now, side: int) -> list[float]:
    """Distances to the turning points of the 1- and 4-hour charts and the other prices that matter, nearest first."""
    out = [p for p, _ in n.marks]
    for k in ("1h", "4h"):
        c = n.tf[k].c[:-1]
        for i in range(2, len(c) - 2):
            w = c[i - 2:i + 3]
            if side > 0 and c[i].high == max(x.high for x in w):
                out.append(c[i].high)
            if side < 0 and c[i].low == min(x.low for x in w):
                out.append(c[i].low)
    return sorted({round(side * (p - n.price), 2) for p in out if side * (p - n.price) > 0})


@dataclass(slots=True)
class Steps:
    setup: Setup | None = None
    last: dict[str, float] = field(default_factory=dict)
    used: set[float] = field(default_factory=set)
    now: str = ""

    def _free(self, k: str, ts: float) -> bool:
        return ts - self.last.get(k, -1e12) >= REST[k]

    def _idea(self, n: Now, k: str, side: int, edge: float, least: float, goals: list[float], why: str, key: float, hold: float | None) -> Idea | None:
        a = n.tf["5m"].atr
        risk = max(side * (n.price - edge) + 0.15 * a, least)
        need = max((2.0 if k == "swing" else 1.3) * risk, 5 * n.cost)
        goal = next((g for g in goals if g >= need), 1.5 * need if k == "swing" else None)
        if goal is None:
            self.last[k] = n.ts - REST[k] + 300                     # no target worth its costs: asked again in five minutes
            return None
        self.last[k] = n.ts
        self.used.add(key)
        tags = dict(share=SHARE[k], lasts=3600.0) | ({"hold": hold} if hold else {"overnight": True})
        return Idea("NIFTY", Side(side), k, n.price, n.price - side * risk, n.price + side * goal, int(n.ts), int(n.ts) + 60, tuple(why.split("; ")), a, needs_touch=False, tags=tags)

    def look(self, n: Now) -> list[Idea]:
        t = trend(n)
        if t is None or any(n.tf.get(k) is None for k in ("5m", "1m")):
            self.now = "not enough candles yet"
            return []
        q, five, one, out, s = n.tf["15m"], n.tf["5m"], n.tf["1m"], [], self.setup
        if s and (not 0 <= n.ts - s.since <= SOON or s.side * (n.price - s.edge) <= 0 or t.side == -s.side):
            self.setup = s = None                                   # too old, proven wrong, or the trend has turned
        if s is None:
            s = self.setup = self._arm(n, q, t)
        where = {1: "trend up", -1: "trend down", 0: "sideways"}[t.side]
        self.now = f"{where} ({t.why}). " + (f"15m setup {'up' if s.side > 0 else 'down'}: {', '.join(s.why)}. Waiting for the {'1m' if s.moved else '5m'} entry" if s else "No 15m setup")
        if s:
            goals = levels(n, s.side)
            if t.side == 0:                                          # in a range the other end is as far as it goes
                w = 0.1 * (t.high - t.low)
                far = t.high - w - n.price if s.side > 0 else n.price - t.low - w
                goals = [g for g in goals if g < far] + ([far] if far > 0 else [])
            if self._free("swing", n.ts) and confirmed(n, five, s.side):
                i = self._idea(n, "swing", s.side, s.edge, 1.2 * five.atr, goals, f"{t.why}; {', '.join(s.why)}; 5m entry with live orders", s.key, None)
                self.setup = None
                out += [i] if i else []
            elif n.ts - s.since >= GO:
                s.moved = True
                f = find(n, five, s.side, "5m")
                if f and self._free("step_scalp", n.ts) and confirmed(n, one, s.side):
                    i = self._idea(n, "step_scalp", s.side, f[0], five.atr, goals, f"{t.why}; 15m: {s.why[0]}; {', '.join(f[1])}; 1m entry with live orders", s.key + 0.3, 5400.0)
                    out += [i] if i else []
        way = "up" if t.side > 0 else "down"
        if t.side and q.trend == way and q.fast and self._free("pullback", n.ts):
            out += self._back(n, q, five, one, -t.side, t)
        return out

    def _arm(self, n: Now, q: View, t: Trend) -> Setup | None:
        wide = t.high - t.low
        for side in (t.side,) if t.side else (1, -1):
            if n.pace and n.pace.runs(-side):
                continue                                             # never against a run
            if not t.side and (wide <= 0 or (n.price - t.low if side > 0 else t.high - n.price) > 0.25 * wide):
                continue                                             # sideways: only from the edge
            f = find(n, q, side, "15m")
            if f is None or (not t.side and len(f[1]) < 2):
                continue
            key = float(round(side * f[0] / max(q.atr, 1e-9)))
            if key not in self.used:
                return Setup(side, f[0], f[1], n.ts, key)
        return None

    def _back(self, n: Now, q: View, five: View, one: View, side: int, t: Trend) -> list[Idea]:
        """The 15 minutes have run ahead of their average and the 5 minutes turn: a small trade back to it."""
        far = side * (q.fast - n.price)
        if far < q.atr or (n.pace and n.pace.state == "fast" and n.pace.runs(-side)):
            return []
        tip = _sweep(five.c, side, n.price, five.atr)
        if tip is None or not confirmed(n, one, side):
            return []
        i = self._idea(n, "pullback", side, tip, five.atr, [far], f"{t.why}; 15m ran {far / q.atr:.1f} ranges ahead of its average and the 5m turned; 1m entry", round(n.ts / 60) + 0.7, 3600.0)
        return [i] if i else []
