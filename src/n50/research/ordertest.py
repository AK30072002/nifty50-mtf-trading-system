"""Does a stock really move the way its orders lean? Asked live, 50 stocks at a time.

NIFTY itself gives one answer per quarter of an hour. The 50 stocks give many, but they mostly move together, so
each stock's share of the NIFTY move (its beta) is taken out first. In 2017-2023 that turned 40 stocks from about
14 independent answers into about 34, so a real effect shows up in days instead of weeks.

Every 15 minutes: note which stocks have orders leaning one way. 15 minutes later: how far did each move that way,
beyond its share of NIFTY's move, in its own average 5-minute ranges? The average over the stocks is one result.
"""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..context.tape import Row
from ..market.model import ClosedCandle
from ..risk.probability import chance_real

EVERY = 900


@dataclass(slots=True)
class _Note:
    symbol: str
    side: int
    price: float
    size: float      # average 5-minute range


class OrderTest:
    def __init__(self, path: str | Path | None = None, lean: float = 0.10, doubt: float = 0.05):
        """lean: net orders in 5 minutes needed, as a share of the usual trade. doubt: how large an average effect was plausible beforehand."""
        self.path = Path(path) if path else None
        self.lean, self.doubt = lean, doubt
        self.beta: dict[str, float] = {}
        self.results: deque[tuple[float, float, int, int, float]] = deque(maxlen=3000)   # time, average move, right, stocks, variance
        self._notes: list[_Note] = []
        self._at = 0.0
        self._nifty = 0.0
        if self.path and self.path.exists():
            self.results.extend(tuple(r) for r in json.loads(self.path.read_text()))

    def learn_beta(self, history: dict[str, list[ClosedCandle]]) -> None:
        five = {s: {c.end: c.close for c in cs if c.end % 300 == 0} for s, cs in history.items()}
        base = five.get("NIFTY", {})
        for s, own in five.items():
            t = sorted(set(own) & set(base)) if s != "NIFTY" else []
            t = [k for k in t if k - 300 in own and k - 300 in base]
            if len(t) < 200:
                continue
            x = np.array([base[k] / base[k - 300] - 1 for k in t])
            y = np.array([own[k] / own[k - 300] - 1 for k in t])
            self.beta[s] = float(np.clip(np.dot(x, y) / max(np.dot(x, x), 1e-12), 0.2, 3.0))

    def look(self, now: float, nifty: float, rows: list[Row], atr5: dict[str, float | None]) -> None:
        slot = now // EVERY * EVERY
        if slot == self._at:
            return
        if self._notes and slot - self._at == EVERY:
            self._score(slot, nifty, {r.symbol: r.price for r in rows})
        self._at, self._nifty = slot, nifty
        self._notes = [_Note(r.symbol, 1 if r.push5 > 0 else -1, r.price, a) for r in rows if abs(r.push5) >= self.lean and r.price and (a := atr5.get(r.symbol))]

    def drop(self) -> None:
        self._notes, self._at = [], 0.0

    def _score(self, now: float, nifty: float, price: dict[str, float]) -> None:
        market = nifty / self._nifty - 1
        got = [n.side * (price[n.symbol] / n.price - 1 - self.beta.get(n.symbol, 1.0) * market) * n.price / n.size for n in self._notes if price.get(n.symbol)]
        if len(got) < 3:
            return
        self.results.append((now, float(np.mean(got)), sum(x > 0 for x in got), len(got), float(np.mean(np.square(got)))))
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(list(self.results)))

    def effect(self) -> tuple[float, float]:
        """Average move with the orders in 15 minutes, pulled towards zero until there is proof, and the variance of one stock's move.
        Both in average 5-minute ranges."""
        if len(self.results) < 5:
            return 0.0, 1.0
        x = np.array([r[1] for r in self.results])
        noise = max(x.var(ddof=1), 1e-6) / len(x)
        return float(x.mean() * self.doubt ** 2 / (self.doubt ** 2 + noise)), float(np.mean([r[4] for r in self.results]))

    def push(self, size: float) -> float:
        """The steady push per point for a stock with this average 5-minute range, never negative."""
        mean, var = self.effect()
        return max(0.0, 2 * mean / var) / size

    def view(self) -> dict:
        n = sum(r[3] for r in self.results)
        return dict(windows=len(self.results), stocks=n, right=sum(r[2] for r in self.results), average=float(np.mean([r[1] for r in self.results])) if self.results else None,
                    real=chance_real([r[1] for r in self.results]))
