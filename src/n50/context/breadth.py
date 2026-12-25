"""Turns 50 stocks into one reading, plus a ranked card for each (videos 7, 17, 19, 21)."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..market.model import Side
from ..market.universe import Member


@dataclass(slots=True)
class StockState:
    member: Member
    open: float | None = None
    prev_close: float | None = None
    last: float | None = None
    vwap: float | None = None
    trend: str = "sideways"
    oi: float | None = None
    oi_open: float | None = None
    high52: float | None = None
    path: list[tuple[int, float]] = field(default_factory=list)  # (ts, % since open)

    @property
    def change(self) -> float | None:
        base = self.prev_close or self.open
        return 100 * (self.last / base - 1) if base and self.last else None

    @property
    def since_open(self) -> float | None:
        return 100 * (self.last / self.open - 1) if self.open and self.last else None

    @property
    def oi_change(self) -> float | None:
        return 100 * (self.oi / self.oi_open - 1) if self.oi and self.oi_open else None

    @property
    def build_up(self) -> str | None:
        p, o = self.since_open, self.oi_change
        if p is None or o is None or abs(o) < 0.1:
            return None
        if o > 0:
            return "long build-up" if p > 0 else "short build-up"
        return "short covering" if p > 0 else "long unwinding"

    @property
    def leaning(self) -> int:
        """+1 above VWAP and up since the open, -1 below and down, else 0."""
        if self.last is None or self.open is None:
            return 0
        v = self.vwap or self.open
        if self.last > v and self.last > self.open:
            return 1
        if self.last < v and self.last < self.open:
            return -1
        return 0


@dataclass(frozen=True, slots=True)
class Breadth:
    covered: float          # share of index weight with data
    direction: float        # -1 to 1, weighted
    up: float               # share of weight leaning up
    down: float
    advancers: int
    decliners: int
    concentration: float    # share of the move supplied by the five largest contributors
    sectors: tuple[tuple[str, float], ...]


class BreadthEngine:
    def __init__(self, members: list[Member], need: float = 0.55, max_concentration: float = 0.80):
        self.stocks = {m.symbol: StockState(m) for m in members}
        self.need = need
        self.max_concentration = max_concentration

    def read(self) -> Breadth | None:
        live = [s for s in self.stocks.values() if s.last is not None and s.open is not None]
        w = sum(s.member.weight for s in live)
        if not w:
            return None
        up = sum(s.member.weight for s in live if s.leaning > 0) / w
        down = sum(s.member.weight for s in live if s.leaning < 0) / w
        contrib = sorted((abs(s.member.weight * s.since_open) for s in live), reverse=True)
        total = sum(contrib)
        sec: dict[str, list[float]] = {}
        for s in live:
            a = sec.setdefault(s.member.sector, [0.0, 0.0])
            a[0] += s.member.weight * s.since_open
            a[1] += s.member.weight
        sectors = tuple(sorted(((k, a / b) for k, (a, b) in sec.items()), key=lambda x: -x[1]))
        return Breadth(w / 100, up - down, up, down, sum(s.since_open > 0 for s in live),
                       sum(s.since_open < 0 for s in live), sum(contrib[:5]) / total if total else 0.0, sectors)

    def allows(self, side: Side) -> tuple[bool, str]:
        b = self.read()
        if b is None or b.covered < 0.8:
            return True, "50-stock check not available"
        share = b.up if side > 0 else b.down
        if share < self.need:
            return False, f"only {share:.0%} of index weight agrees (needs {self.need:.0%})"
        if b.concentration > self.max_concentration:
            return False, f"five stocks supply {b.concentration:.0%} of the move"
        return True, f"{share:.0%} of index weight agrees"

    def allows_stock(self, symbol: str, side: Side) -> tuple[bool, str]:
        """A stock trade needs the stock leaning its way and the market not leaning strongly the other way."""
        c = self.conviction(symbol)
        if side * (c - 50) < 5:
            return False, f"strength is only {c:.0f} out of 100"
        b = self.read()
        if b is not None and b.covered >= 0.8 and (b.down if side > 0 else b.up) >= self.need:
            return False, "most of the index is moving the other way"
        return True, f"strength {c:.0f} out of 100"

    def conviction(self, symbol: str) -> float:
        return next((c for s, c in self.ranked() if s.member.symbol == symbol), 50.0)

    def ranked(self) -> list[tuple[StockState, float]]:
        """Conviction from 0 to 100; above 50 is bullish."""
        out = []
        for s in self.stocks.values():
            c = s.since_open
            if c is None:
                continue
            x = max(-1.0, min(1.0, c / 2.0)) * 0.45 + 0.25 * s.leaning
            x += 0.15 * {"up": 1, "down": -1}.get(s.trend, 0)
            x += 0.15 * {"long build-up": 1, "short covering": 0.4, "long unwinding": -0.4,
                         "short build-up": -1}.get(s.build_up or "", 0)
            out.append((s, 50 + 50 * x))
        return sorted(out, key=lambda t: -t[1])
