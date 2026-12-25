"""Scores every setup on live prices, including those the paper account did not take."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..market.clock import hours_for, ist_date
from ..risk.probability import chance_real, wilson
from ..signals.idea import Idea


def typical_cost(symbol: str, price: float) -> float:
    """Charges, bid-ask gap and slippage of a round trip, in points of the index or stock."""
    return 4.8 * price / 26000 if symbol == "NIFTY" else 0.0015 * price


@dataclass(slots=True)
class _Open:
    idea: Idea
    entry: float | None = None


class Scoreboard:
    def __init__(self, bench_after: int = 30, proven: tuple[str, ...] = ()):
        """A proven setup has years of history behind it, so a short losing run alone does not bench it."""
        self.bench_after, self.proven = bench_after, proven
        self.results: dict[str, deque] = {}      # strategy -> (day, R after costs)
        self._open: dict[tuple[str, str], _Open] = {}
        self._by_symbol: dict[str, set[tuple[str, str]]] = {}
        self.on_result = lambda strategy, day, r: None

    def add(self, i: Idea) -> None:
        k = (i.symbol, i.strategy)
        if k not in self._open and i.risk > 0:
            self._open[k] = _Open(i)
            self._by_symbol.setdefault(i.symbol, set()).add(k)

    def price(self, symbol: str, p: float, ts: float) -> None:
        for k in tuple(self._by_symbol.get(symbol, ())):
            o = self._open[k]
            i, s = o.idea, o.idea.side
            late = ts >= hours_for(ist_date(i.created)).cash_close - 600
            if o.entry is None:
                if ts >= i.expires or late or s * (p - i.stop) <= 0 or s * (p - i.target) >= 0:
                    self._drop(k)
                elif not i.needs_touch or s * (p - i.entry) <= 0:
                    o.entry = p
                continue
            if s * (p - i.stop) <= 0 or s * (p - i.target) >= 0 or late:
                risk = s * (o.entry - i.stop)
                if risk > 0:
                    self.record(i.strategy, ist_date(i.created).isoformat(), (s * (p - o.entry) - typical_cost(symbol, p)) / risk)
                self._drop(k)

    def _drop(self, k) -> None:
        del self._open[k]
        self._by_symbol[k[0]].discard(k)

    def record(self, strategy: str, day: str, r: float, tell: bool = True) -> None:
        self.results.setdefault(strategy, deque(maxlen=2000)).append((day, r))
        if tell:
            self.on_result(strategy, day, r)

    def count(self, strategy: str) -> int:
        return len(self.results.get(strategy, ()))

    def benched(self, strategy: str) -> str | None:
        """A setup that loses over its latest live results is watched, not traded, until it recovers."""
        r = [x for _, x in self.results.get(strategy, ())][-self.bench_after:]
        if len(r) < self.bench_after or sum(r) > 0:
            return None
        if strategy in self.proven and (chance_real(r) or 0.0) >= 0.2:
            return None
        return f"watch only: lost over its last {len(r)} live results"

    def table(self) -> list[dict]:
        out, tries = [], max(1, len(self.results))
        for k, v in sorted(self.results.items()):
            r = [x for _, x in v]
            w = sum(x > 0 for x in r)
            out.append(dict(name=k, n=len(r), wins=w, range=wilson(w, len(r)), avg=sum(r) / len(r), real=chance_real(r, tries), benched=self.benched(k) is not None))
        return out
