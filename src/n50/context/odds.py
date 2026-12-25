"""The formula from video 2: start at 50:50 and let each piece of live evidence shift the odds.

    odds up  =  1 x 1.17 (momentum) x 1.23 (price above VWAP) x 1.18 (volume)  =  1.70   ->   63%

Evidence pointing down divides instead of multiplying. The three multipliers in the video are only
starting points. Order flow and the rest start at x1.00, which means "not proven yet". After every
live outcome all multipliers are corrected, so evidence that keeps being wrong fades to x1.00 or below.

An outcome is which comes first: NIFTY moving one average 5-minute range up, or the same distance down.
"""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from math import exp, log
from pathlib import Path

import numpy as np

EVIDENCE: tuple[tuple[str, str, float], ...] = (
    ("momentum", "Momentum", 1.17),
    ("vwap", "VWAP side", 1.23),
    ("volume", "Volume behind it", 1.18),
    ("stocks", "50-stock orders", 1.0),
    ("futures", "Futures orders", 1.0),
    ("waiting", "Waiting orders", 1.0),
    ("breadth", "Stocks agreeing", 1.0),
    ("frames", "5m, 15m, 1h trend", 1.0),
)
KEYS = tuple(k for k, _, _ in EVIDENCE)


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return log(p / (1 - p))


def reach_target(p_up: float, side: int, barrier: float, target: float, stop: float) -> float:
    """Chance of moving `target` points for us before `stop` points against us.

    p_up is the chance of +barrier before -barrier. The same steady push is carried over to the new distances.
    """
    k = side * logit(p_up) / barrier
    if abs(k) * max(target, stop) < 1e-6:
        return stop / (target + stop)
    if k * stop > 500:
        return 1.0
    return (1 - exp(k * stop)) / (exp(-k * target) - exp(k * stop))


@dataclass(slots=True)
class Bet:
    """One live test of the odds. It is scored only after the market has answered."""

    ts: float
    price: float
    barrier: float
    x: tuple[int, ...]
    p: float


class LiveOdds:
    def __init__(self, path: str | Path | None = None, trust: float = 0.15, limit: float = 1500.0):
        """trust is how far, in log odds, a starting multiplier may plausibly be off. limit is seconds to wait."""
        self.path = Path(path) if path else None
        self.w = np.array([log(m) for _, _, m in EVIDENCE])
        self.info = np.eye(len(KEYS)) / trust ** 2
        self.limit = limit
        self.bet: Bet | None = None
        self.results: deque[tuple[float, float, int]] = deque(maxlen=5000)  # (time, probability said, 1 if up)
        self.sideways = 0
        self.seen = {k: [0, 0] for k in KEYS}   # times it pointed somewhere, times it was right
        self.now: dict[str, int] = dict.fromkeys(KEYS, 0)
        self.p = 0.5
        self._load()

    # -- the formula ------------------------------------------------------------------------
    def read(self, evidence: dict[str, int]) -> float:
        self.now = {k: int(evidence.get(k, 0)) for k in KEYS}
        z = float(np.dot(self.w, [self.now[k] for k in KEYS]))
        self.p = 1 / (1 + exp(-z))
        return self.p

    def multiplier(self, key: str) -> float:
        return exp(float(self.w[KEYS.index(key)]))

    # -- learning from the live market ---------------------------------------------------------
    def follow(self, ts: float, price: float, barrier: float | None) -> int | None:
        """Call on every NIFTY price. Returns 1 or 0 when a test finishes."""
        b = self.bet
        if b is not None:
            if ts < b.ts or ts - b.ts > self.limit:
                self.sideways += ts >= b.ts
                self.bet = None
            elif price >= b.price + b.barrier:
                return self._learn(ts, 1)
            elif price <= b.price - b.barrier:
                return self._learn(ts, 0)
        if self.bet is None and barrier and any(self.now.values()):
            self.bet = Bet(ts, price, barrier, tuple(self.now[k] for k in KEYS), self.p)
        return None

    def drop(self) -> None:
        """Forget an unfinished test, at the end of a day or after a gap in prices."""
        self.bet = None

    def _learn(self, ts: float, up: int) -> int:
        b = self.bet
        self.bet = None
        self.results.append((ts, b.p, up))
        for k, e in zip(KEYS, b.x):
            if e:
                self.seen[k][0] += 1
                self.seen[k][1] += (e > 0) == bool(up)
        x = np.array(b.x, float)
        p = 1 / (1 + exp(-float(np.dot(self.w, x))))
        self.info = self.info + p * (1 - p) * np.outer(x, x)
        self.w = self.w + np.linalg.solve(self.info, x * (up - p))
        self._save()
        return up

    # -- how good has it been --------------------------------------------------------------------
    def score(self, lean: float = 0.55) -> dict:
        r = [(p if p >= 0.5 else 1 - p, up == (p >= 0.5)) for _, p, up in self.results]
        strong = [(p, ok) for p, ok in r if p >= lean]
        n = len(r)
        return dict(tests=n, sideways=self.sideways, right=sum(ok for _, ok in r), strong=len(strong), strong_right=sum(ok for _, ok in strong),
                    strong_said=sum(p for p, _ in strong) / len(strong) if strong else None,
                    error=sum((p - up) ** 2 for _, p, up in self.results) / n if n else None)  # 0.25 is a coin toss

    def table(self) -> list[dict]:
        return [dict(key=k, name=name, start=start, now=round(self.multiplier(k), 3), side=self.now[k], n=self.seen[k][0], right=self.seen[k][1])
                for k, name, start in EVIDENCE]

    # -- keeping it between days --------------------------------------------------------------------
    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        d = dict(keys=KEYS, w=self.w.tolist(), info=self.info.tolist(), results=list(self.results), sideways=self.sideways, seen=self.seen)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(self.path)

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        d = json.loads(self.path.read_text())
        if tuple(d["keys"]) != KEYS:
            return  # the evidence list has changed, so old learning no longer fits
        self.w, self.info = np.array(d["w"]), np.array(d["info"])
        self.results.extend(tuple(r) for r in d["results"])
        self.sideways, self.seen = d["sideways"], d["seen"]


def gather(*, move5: float, atr5: float | None, price: float | None, vwap: float | None, busy: float | None, stock_push: float,
           fut_lean: float, fut_busy: float | None, waiting: float | None, up_share: float, down_share: float,
           trends: tuple[str | None, ...]) -> dict[str, int]:
    """Turns raw live readings into evidence: 1 points up, -1 points down, 0 says nothing."""
    s = lambda x, need: 0 if x is None or abs(x) < need else (1 if x > 0 else -1)  # noqa: E731
    a = atr5 or 0.0
    mom = s(move5, 0.4 * a) if a else 0
    loud = max(busy or 0.0, fut_busy or 0.0) >= 1.3
    ups, downs = trends.count("up"), trends.count("down")
    return dict(momentum=mom, vwap=s(price - vwap, 0.15 * a) if price and vwap and a else 0, volume=mom if loud else 0, stocks=s(stock_push, 0.08),
                futures=s(fut_lean, 0.12), waiting=s(waiting, 0.10), breadth=1 if up_share >= 0.55 else -1 if down_share >= 0.55 else 0,
                frames=1 if ups >= 2 and not downs else -1 if downs >= 2 and not ups else 0)
