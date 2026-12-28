"""The large moves of the week, and what the system did in each of them."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .cases import Case, label
from .chart import Chart
from .names import NIFTY, SETUPS

LARGE = 0.004                                  # about 100 points: a move that could pay for the costs several times


@dataclass(slots=True)
class Move:
    market: str
    a: float
    b: float
    p: float
    q: float
    done: bool

    @property
    def side(self) -> int:
        return 1 if self.q > self.p else -1

    @property
    def share(self) -> float:
        return self.q / self.p - 1


def find(ch: Chart, market: str, began: float, ended: float) -> list[Move]:
    """From turning point to turning point; a turn counts once price has come back by half a large move."""
    k = ch.between(began, ended - 60)
    t, c = ch.t[k], ch.c[k]
    if len(c) < 30:
        return []
    need, back = LARGE, LARGE / 2
    lo = hi = 0
    turns: list[int] = []
    side = 0
    for i in range(1, len(c)):
        lo, hi = (i if c[i] < c[lo] else lo), (i if c[i] > c[hi] else hi)
        if side >= 0 and c[i] <= c[hi] * (1 - back) and hi >= (turns[-1] if turns else 0):
            turns.append(hi)
            side, lo = -1, i
        elif side <= 0 and c[i] >= c[lo] * (1 + back) and lo >= (turns[-1] if turns else 0):
            turns.append(lo)
            side, hi = 1, i
    ends = [0, *turns, hi if side > 0 else lo] if turns else [0, max(lo, hi)]
    out = []
    for n, (a, b) in enumerate(zip(ends, ends[1:])):
        if b > a and abs(c[b] / c[a] - 1) >= need:
            out.append(Move(market, float(t[a]) + 60, float(t[b]) + 60, float(c[a]), float(c[b]), n < len(ends) - 2))
    return out


def tell(m: Move, cs: list[Case]) -> dict:
    """What the system did while NIFTY moved, and why it did not take part."""
    here = [c for c in cs if c.market == NIFTY and m.a <= c.ts <= m.b]
    own = [c for c in here if c.account]
    good, bad = [c for c in own if c.side == m.side], [c for c in own if c.side != m.side]
    base = [c for c in here if c.base and not c.account]
    help_ = [c for c in here if not c.base and c.side == m.side]
    why = [f"a signal in the right direction was refused: {x}" for x in dict.fromkeys(c.refused.split(":")[0] if len(c.refused) > 90 else c.refused for c in base if c.side == m.side and c.refused)][:3]
    views = [label(c.why) for c in here if label(c.why)]
    wrong = [v for v in views if re.search(r"1h sideways|nowhere", v) or ("1h down" if m.side > 0 else "1h up") in v]
    if views and len(wrong) >= 0.5 * len(views):
        why.append(f"in this time the system saw no {'up' if m.side > 0 else 'down'} trend: {max(set(wrong), key=wrong.count)}")
    if not good and not why:
        why.append("none of the main setups was confirmed in this direction")
    first = min(help_, key=lambda c: c.ts) if help_ else None
    return dict(move=m, good=good, bad=bad, why=why, first=first and (SETUPS.get(first.setup, first.setup), first.ts, first.price))
