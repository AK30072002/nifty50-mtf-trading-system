"""Prices where much was traded yesterday (the video of 1 December on volume by price), and India VIX (the video of 23 December).
The limits are those of the check on the NIFTY future of 2008 to 2023, fixed on 29 December before the first trade."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import numpy as np

from n50.market.clock import ist_date

from .names import NIFTY, STOCKS

STEP = 2e-4                                    # one price step: 0.02%, about 5 points of NIFTY
BANDS = ((12, "below 12"), (15, "12 to 15"), (20, "15 to 20"), (25, "20 to 25"), (999, "above 25"))
SPOT = {"with": "Left it in yesterday's direction, as in the video", "against": "Left it against yesterday's direction", "none": "Not near one"}


@dataclass(frozen=True, slots=True)
class Zone:
    low: float
    high: float
    top: bool                                  # the busiest price of the day


def zones(h: np.ndarray, l: np.ndarray, v: np.ndarray) -> list[Zone]:  # noqa: E741
    """Peaks of the volume by price of one day: at least average, and at least 30% above the dips beside them. The busiest price always counts."""
    lo, s = float(l.min()), float(l.min()) * STEP
    n = int((float(h.max()) - lo) / s) + 1
    a, b = ((l - lo) / s).astype(int), np.minimum(((h - lo) / s).astype(int), n - 1)
    q = np.zeros(n + 1)
    w = v / (b - a + 1)
    np.add.at(q, a, w)
    np.add.at(q, b + 1, -w)
    k = np.exp(-0.5 * (np.arange(-6, 7) / 2) ** 2)
    x = np.convolve(np.pad(np.cumsum(q)[:n], 6), k / k.sum(), "valid")
    out, best = [], int(np.argmax(x))
    for i in range(n):
        if i != best:
            if not (0 < i < n - 1 and x[i] >= x[i - 1] and x[i] > x[i + 1] and x[i] >= x.mean()):
                continue
            dips = []
            for side in (x[:i][::-1], x[i + 1:]):
                j = int(np.argmax(side > x[i])) if (side > x[i]).any() else len(side)
                dips.append(float(side[:j].min()) if j else float(x[i]))
            if 1 - max(dips) / x[i] < 0.30:
                continue
        a = b = i
        while a > 0 and x[a - 1] >= 0.7 * x[i] and i - a < 4:
            a -= 1
        while b < n - 1 and x[b + 1] >= 0.7 * x[i] and b - i < 4:
            b += 1
        out.append(Zone(lo + a * s, lo + (b + 1) * s, i == best))
    return out


class Busy:
    def __init__(self, candles: dict, k: str):
        tot: dict[int, float] = {}
        for rows in [candles.get(s, []) for s in STOCKS] if k == NIFTY else [candles.get(k, [])]:      # the index has no volume of its own: the rupees of its 50 stocks stand in
            for r in rows:
                tot[int(r[0])] = tot.get(int(r[0]), 0.0) + r[5]
        by: dict = {}
        for r in candles.get(k, []):
            by.setdefault(ist_date(r[0]), []).append(r)
        self.days = sorted(by)
        self.zones, self.way = {}, {}
        for d in self.days:
            x = np.array(by[d], float)
            v = np.array([tot.get(int(t), 0.0) for t in x[:, 0]])
            if len(x) >= 300 and v.sum() > 0:
                self.zones[d] = zones(x[:, 2], x[:, 3], v)
                self.way[d] = int(np.sign(x[-1, 4] - x[0, 1]))

    def look(self, ts: float, p: float, side: int, stop: float, target: float) -> dict:
        """Did the signal start at a busy price of yesterday, and is there one just ahead? Uses only the finished day before."""
        i = bisect_left(self.days, ist_date(ts))
        d = self.days[i - 1] if i else None
        if d not in self.zones:
            return {}
        out = dict(spot="none", start=None, ahead=None)
        for z in self.zones[d]:
            near, back = (z.high, z.low) if side > 0 else (z.low, z.high)
            if side * (p - back) >= 0 and side * (p - near) <= 0.001 * p:
                out["spot"], out["start"] = "with" if self.way[d] == side else "against", (z.low, z.high, z.top)
            gap = side * (back - p)
            if 0.15 * stop < gap < 0.5 * target and (out["ahead"] is None or gap < side * (out["ahead"][0 if side > 0 else 1] - p)):
                out["ahead"] = (z.low, z.high, z.top)
        return out


def vix_at(rows: list, ts: float) -> float | None:
    """India VIX of the last finished minute, at most four days old."""
    i = bisect_right(rows, [ts - 60, float("inf")]) - 1
    return rows[i][1] if i >= 0 and ts - rows[i][0] < 4 * 86400 else None


def band(v: float) -> str:
    return next(n for x, n in BANDS if v < x)
