"""Chances, measured from data (videos 2, 3 and 16)."""
from __future__ import annotations

from dataclasses import dataclass
from math import e, sqrt
from statistics import NormalDist

import numpy as np


@dataclass(frozen=True, slots=True)
class PathOdds:
    target: float
    stop: float
    neither: float


def path_odds(returns: np.ndarray, spot: float, side: int, stop: float, target: float, bars: int,
              paths: int = 10_000, seed: int = 11) -> PathOdds | None:
    """Replay the rest of the session many times by resampling recent 1-minute moves in blocks.

    The average move is removed first, so this shows what luck alone would do from here.
    """
    r = np.asarray(returns, float)
    if len(r) < 60 or bars < 1:
        return None
    r = r - r.mean()
    rng = np.random.default_rng(seed)
    block = 5
    n = -(-bars // block)
    start = rng.integers(0, len(r) - block + 1, size=(paths, n))
    idx = (start[..., None] + np.arange(block)).reshape(paths, -1)[:, :bars]
    p = spot * np.exp(np.cumsum(r[idx], axis=1))
    hit_t = side * (p - target) >= 0
    hit_s = side * (p - stop) <= 0
    ft = np.where(hit_t.any(1), hit_t.argmax(1), bars + 1)
    fs = np.where(hit_s.any(1), hit_s.argmax(1), bars + 1)
    t, s = float((ft < fs).mean()), float((fs < ft).mean())
    return PathOdds(t, s, 1 - t - s)


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% range for a win rate."""
    if n == 0:
        return 0.0, 1.0
    p = wins / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def bootstrap_mean(x, draws: int = 5000, seed: int = 3) -> tuple[float, float, float]:
    """Mean with its 95% range."""
    a = np.asarray(x, float)
    if len(a) == 0:
        return 0.0, 0.0, 0.0
    rng = np.random.default_rng(seed)
    m = a[rng.integers(0, len(a), size=(draws, len(a)))].mean(1)
    lo, hi = np.percentile(m, [2.5, 97.5])
    return float(a.mean()), float(lo), float(hi)


def chance_real(results, tries: int = 1) -> float | None:
    """Chance that the true average is above zero, after allowing for luck (deflated Sharpe ratio, Bailey and Lopez de Prado).

    With several setups on trial, the best one looks good even when none of them works. `tries` is how many there were.
    """
    x = np.asarray(results, float)
    n = len(x)
    if n < 10 or x.std() == 0:
        return None
    s = float(x.mean() / x.std())
    z = (x - x.mean()) / x.std()
    skew, tails = float((z ** 3).mean()), float((z ** 4).mean())
    q = NormalDist().inv_cdf
    lucky = ((1 - 0.5772) * q(1 - 1 / tries) + 0.5772 * q(1 - 1 / (tries * e))) / sqrt(n) if tries > 1 else 0.0
    return NormalDist().cdf((s - lucky) * sqrt(n - 1) / sqrt(max(1e-9, 1 - skew * s + (tails - 1) / 4 * s * s)))


class TrackRecord:
    """Hit rate per strategy. Reports nothing until there are enough trades."""

    def __init__(self, need: int = 30):
        self.need = need
        self._r: dict[str, list[tuple[bool, float]]] = {}

    def add(self, strategy: str, win: bool, net: float) -> None:
        self._r.setdefault(strategy, []).append((win, net))

    def rate(self, strategy: str) -> float | None:
        r = self._r.get(strategy, [])
        return sum(w for w, _ in r) / len(r) if len(r) >= self.need else None

    def value(self, strategy: str) -> float | None:
        """Average net rupees per trade."""
        r = self._r.get(strategy, [])
        return sum(n for _, n in r) / len(r) if len(r) >= self.need else None
