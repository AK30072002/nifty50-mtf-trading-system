"""Where the orders are going, live, for each of the 50 stocks (videos 17 and 19), and what that does to NIFTY.

Every price update carries the day's volume so far. The increase since the last update is what just
traded. It counts as buying if it traded at or above the seller's price, and as selling if at or below
the buyer's price. Between the two, the direction of the last price change decides.

    order push  =  (bought - sold, in rupees)  /  (rupees that usually trade in the same minutes)

A push of +0.5 means net buying worth half of a normal period's whole trade.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import tanh

from ..market.model import ClosedCandle, Side, Tick
from ..market.universe import Member

SESSION_MINUTES = 375


@dataclass(slots=True)
class Minute:
    start: int
    bought: float = 0.0   # rupees
    sold: float = 0.0
    high: float = float("-inf")
    low: float = float("inf")
    close: float = 0.0

    @property
    def total(self) -> float:
        return self.bought + self.sold

    @property
    def net(self) -> float:
        return self.bought - self.sold


@dataclass(frozen=True, slots=True)
class Block:
    """The price zone where one burst of large orders traded."""

    side: Side
    low: float
    high: float
    made: int       # end of the minute that completed it
    value: float    # net rupees
    times: float    # how many times the usual trade


@dataclass(frozen=True, slots=True)
class Print:
    ts: float
    side: int
    qty: float
    price: float

    @property
    def value(self) -> float:
        return self.qty * self.price


class UsualVolume:
    """Average rupees traded in each minute of the day, from recent history."""

    def __init__(self) -> None:
        self._sum = [0.0] * SESSION_MINUTES
        self._days: set[int] = set()

    @staticmethod
    def slot(ts: float) -> int:
        return int((ts + 19800) % 86400 // 60) - 555  # minutes since 9:15

    def add(self, c: ClosedCandle) -> None:
        i = self.slot(c.start)
        if 0 <= i < SESSION_MINUTES and c.volume:
            self._sum[i] += c.volume * (c.high + c.low + c.close) / 3
            self._days.add((c.start + 19800) // 86400)

    @property
    def days(self) -> int:
        return len(self._days)

    def expected(self, ts: float, minutes: int) -> float | None:
        """Usual trade over the `minutes` ending at ts. Neighbouring minutes are averaged to steady it."""
        if self.days < 3:
            return None
        end = min(SESSION_MINUTES - 1, max(0, self.slot(ts)))
        a = max(0, end - minutes + 1)
        lo, hi = max(0, a - 2), min(SESSION_MINUTES, end + 3)
        s = sum(self._sum[lo:hi]) / (hi - lo) * (end - a + 1) / self.days
        return s or None


class Tape:
    """Signed volume of one stock or future."""

    def __init__(self, symbol: str, burst: float = 2.5, lean: float = 0.25, day_value: float | None = None):
        self.symbol = symbol
        self.burst, self.lean = burst, lean
        self.usual = UsualVolume()
        self.minutes: deque[Minute] = deque(maxlen=SESSION_MINUTES + 30)
        self.blocks: deque[Block] = deque(maxlen=12)
        self.prints: deque[Print] = deque(maxlen=40)
        self.at_price: dict[float, list[float]] = {}   # price -> [sold qty, bought qty], today
        self.bought = self.sold = 0.0                  # quantities today
        self.bought_value = self.sold_value = 0.0
        self.price = self.vwap = self.prev_close = self.open = None
        self.buy_orders = self.sell_orders = None
        self.oi = self.oi_prev = None
        self.day: int | None = None
        self._total = self._bid = self._ask = None
        self._side = 0
        self._sizes: deque[float] = deque(maxlen=400)

    # -- input -------------------------------------------------------------------------
    def update(self, t: Tick) -> Print | None:
        d = int((t.ts + 19800) // 86400)
        if d != self.day:
            self._new_day(d)
        if self.open is None:
            self.open = t.price
        # The quote standing before this trade decides who was in a hurry.
        if self._ask and t.price >= self._ask:
            side = 1
        elif self._bid and t.price <= self._bid:
            side = -1
        elif self.price is None or t.price == self.price:
            side = self._side
        else:
            side = 1 if t.price > self.price else -1
        qty = t.qty or 0.0
        if t.volume_total is not None:
            qty = max(0.0, t.volume_total - self._total) if self._total is not None else 0.0
            self._total = max(t.volume_total, self._total or 0.0)
        self._bid, self._ask, self._side, self.price = t.bid, t.ask, side, t.price
        self.vwap = t.vwap or self.vwap
        self.prev_close = t.prev_close or self.prev_close
        if t.buy_orders is not None:
            self.buy_orders, self.sell_orders = t.buy_orders, t.sell_orders
        m = self._minute(t.ts)
        m.high, m.low, m.close = max(m.high, t.price), min(m.low, t.price), t.price
        if qty <= 0 or side == 0:
            return None
        v = qty * t.price
        cell = self.at_price.setdefault(self._bucket(t.price), [0.0, 0.0])
        if side > 0:
            m.bought, self.bought, self.bought_value = m.bought + v, self.bought + qty, self.bought_value + v
            cell[1] += qty
        else:
            m.sold, self.sold, self.sold_value = m.sold + v, self.sold + qty, self.sold_value + v
            cell[0] += qty
        big = None
        if len(self._sizes) >= 50 and v >= 2_500_000 and v >= 8 * sorted(self._sizes)[len(self._sizes) // 2]:
            big = Print(t.ts, side, qty, t.price)
            self.prints.append(big)
        self._sizes.append(v)
        return big

    def _bucket(self, p: float) -> float:
        g = max(0.05, round((self.open or p) * 0.0005, 2))
        return round(round(p / g) * g, 2)

    def _new_day(self, d: int) -> None:
        self.day = d
        self.minutes.clear()
        self.blocks.clear()
        self.prints.clear()
        self.at_price = {}
        self.bought = self.sold = self.bought_value = self.sold_value = 0.0
        self.open = self._total = self._bid = self._ask = self.vwap = None
        self._side = 0

    def _minute(self, ts: float) -> Minute:
        s = int(ts // 60 * 60)
        if not self.minutes or self.minutes[-1].start < s:
            if self.minutes:
                self._look_for_block()
            self.minutes.append(Minute(s))
        return self.minutes[-1]

    def _look_for_block(self) -> None:
        """Called when a minute ends. One or two minutes of unusual, one-sided trade leave a block."""
        for n in (1, 2):
            ms = list(self.minutes)[-n:]
            if len(ms) < n:
                return
            total, net = sum(m.total for m in ms), sum(m.net for m in ms)
            usual = self.usual.expected(ms[-1].start, n) or self._own_average(n)
            if not usual or total < self.burst * usual or abs(net) < self.lean * total:
                continue
            lo, hi = min(m.low for m in ms), max(m.high for m in ms)
            side = Side.LONG if net > 0 else Side.SHORT
            end = ms[-1].start + 60
            if self.blocks and self.blocks[-1].side is side and self.blocks[-1].made >= ms[0].start:
                b = self.blocks.pop()  # the same burst going on: widen the zone instead of adding a second
                lo, hi, net = min(lo, b.low), max(hi, b.high), max(net, b.value, key=abs)
            self.blocks.append(Block(side, lo, hi, end, net, total / usual))
            return

    def _own_average(self, minutes: int) -> float | None:
        ms = list(self.minutes)[:-minutes]
        return minutes * sum(m.total for m in ms) / len(ms) if len(ms) >= 15 else None

    # -- readings --------------------------------------------------------------------------
    def _last(self, now: float, minutes: int) -> list[Minute]:
        cut = now - minutes * 60
        out = []
        for m in reversed(self.minutes):
            if m.start + 60 <= cut:
                break
            out.append(m)
        return out

    def push(self, now: float, minutes: int = 5) -> float:
        """Net rupees bought, as a share of what usually trades in these minutes. Capped at +-3."""
        ms = self._last(now, minutes)
        usual = self.usual.expected(now, minutes) or self._own_average(minutes) or sum(m.total for m in ms)
        return max(-3.0, min(3.0, sum(m.net for m in ms) / usual)) if usual else 0.0

    def busy(self, now: float, minutes: int = 5) -> float | None:
        """Trade in these minutes against the usual. 2.0 means twice as much."""
        usual = self.usual.expected(now, minutes) or self._own_average(minutes)
        return sum(m.total for m in self._last(now, minutes)) / usual if usual else None

    def lean_now(self, now: float, minutes: int = 3) -> float:
        """-1 all selling, +1 all buying."""
        ms = self._last(now, minutes)
        t = sum(m.total for m in ms)
        return sum(m.net for m in ms) / t if t else 0.0

    @property
    def delta(self) -> float:
        """Shares bought minus sold today."""
        return self.bought - self.sold

    @property
    def waiting(self) -> float | None:
        """Orders waiting in the book: +1 all buyers, -1 all sellers. These can be cancelled at any time."""
        if self.buy_orders is None or self.sell_orders is None or not self.buy_orders + self.sell_orders:
            return None
        return (self.buy_orders - self.sell_orders) / (self.buy_orders + self.sell_orders)

    @property
    def change(self) -> float | None:
        return 100 * (self.price / self.prev_close - 1) if self.price and self.prev_close else None

    def block(self, side: Side) -> Block | None:
        """Newest block on this side that price has not closed through."""
        for b in reversed(self.blocks):
            if b.side is side and self.price is not None and side * (self.price - (b.low if side > 0 else b.high)) > 0:
                return b
        return None


@dataclass(slots=True)
class Row:
    symbol: str
    name: str
    sector: str
    weight: float
    price: float
    change: float
    push5: float
    push30: float
    score: float          # -100 to 100
    net5: float           # rupees
    net30: float
    net_day: float
    delta: float
    busy: float | None
    vwap: float | None
    waiting: float | None
    points: float         # NIFTY points added today
    points5: float        # and in the last five minutes
    block: Block | None


class FlowBoard:
    """All 50 stocks side by side, and what they add up to for NIFTY."""

    def __init__(self, members: list[Member]):
        self.members = {m.symbol: m for m in members}
        self.tapes = {s: Tape(s) for s in self.members}
        self.nifty_prev: float | None = None
        self.nifty: float | None = None
        self._path: dict[str, deque] = {s: deque(maxlen=90) for s in self.members}   # (ts, points) every 5 seconds
        self._npath: deque = deque(maxlen=90)
        self.rows: list[Row] = []

    def learn_usual(self, symbol: str, candles: list[ClosedCandle], days: int = 20) -> None:
        if symbol in self.tapes and candles:
            cut = candles[-1].start - days * 1.5 * 86400
            for c in candles:
                if c.start >= cut:
                    self.tapes[symbol].usual.add(c)

    def points(self, symbol: str) -> float:
        """NIFTY points this stock has added since yesterday: index close x weight x price change."""
        c = self.tapes[symbol].change
        return (self.nifty_prev or 0.0) * self.members[symbol].weight / 100 * c / 100 if c is not None else 0.0

    def refresh(self, now: float) -> list[Row]:
        rows = []
        for s, t in self.tapes.items():
            if t.price is None:
                continue
            m, pts = self.members[s], self.points(s)
            path = self._path[s]
            if not path or now - path[-1][0] >= 5:
                path.append((now, pts))
            old = next((p for ts, p in path if ts >= now - 300), pts)
            p5, p30 = t.push(now, 5), t.push(now, 30)
            side = 0.0 if t.vwap is None else (1.0 if t.price > t.vwap else -1.0)
            score = 100 * tanh(1.1 * p5 + 0.9 * p30 + 0.15 * side)
            net5 = sum(k.net for k in t._last(now, 5))
            b = t.block(Side.LONG if score >= 0 else Side.SHORT)
            rows.append(Row(s, m.name, m.sector, m.weight, t.price, t.change or 0.0, p5, p30, score, net5, sum(k.net for k in t._last(now, 30)),
                            t.bought_value - t.sold_value, t.delta, t.busy(now, 5), t.vwap, t.waiting, pts, pts - old, b))
        if self.nifty is not None and (not self._npath or now - self._npath[-1][0] >= 5):
            self._npath.append((now, self.nifty))
        self.rows = sorted(rows, key=lambda r: -r.score)
        return self.rows

    @property
    def covered(self) -> float:
        return sum(r.weight for r in self.rows) / 100

    def index_push(self, minutes: int = 5) -> float:
        """Order push of the 50 stocks, each counted by its weight in NIFTY."""
        w = sum(r.weight for r in self.rows)
        return sum(r.weight * (r.push5 if minutes == 5 else r.push30) for r in self.rows) / w if w else 0.0

    def index_waiting(self) -> float | None:
        r = [(x.weight, x.waiting) for x in self.rows if x.waiting is not None]
        w = sum(a for a, _ in r)
        return sum(a * b for a, b in r) / w if w else None

    def index_busy(self) -> float | None:
        r = [(x.weight, x.busy) for x in self.rows if x.busy is not None]
        w = sum(a for a, _ in r)
        return sum(a * b for a, b in r) / w if w else None

    def index_leaning(self) -> tuple[float, float]:
        """Share of index weight with clear net buying, and with clear net selling."""
        w = sum(r.weight for r in self.rows) or 1.0
        return (sum(r.weight for r in self.rows if r.push5 > 0.05) / w, sum(r.weight for r in self.rows if r.push5 < -0.05) / w)

    def nifty_move(self, now: float, seconds: int = 300) -> float:
        old = next((p for ts, p in self._npath if ts >= now - seconds), self.nifty or 0.0)
        return (self.nifty or 0.0) - old

    def top(self, side: Side, n: int = 3) -> list[Row]:
        r = [x for x in (self.rows if side > 0 else reversed(self.rows)) if side * x.score > 20]
        return r[:n]
