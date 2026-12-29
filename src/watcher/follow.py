"""The trade of the volume video, followed live on paper beside the account: price comes back to a price where much was traded yesterday,
a 3-minute candle closes back out of it, and the trade goes that way. The same trade at random prices of yesterday shows what is only luck.
All limits were fixed on 29 December before the market opened, and stay the same all week. The running test does not know of it."""
from __future__ import annotations

import csv
import io
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from zlib import crc32

import numpy as np

from n50.market.clock import ist_date
from n50.research.scoreboard import typical_cost

from .busy import STEP, Busy, Zone
from .names import NIFTY, STOCKS, ist, price

KIND = {"video": "As in the video, in yesterday's direction", "other": "At a busy price, but against yesterday's direction", "random": "The same trade at random prices of yesterday"}
AWAY, THROUGH, TARGET, ENOUGH = 0.0015, 0.002, 2.0, 20


@dataclass(slots=True)
class Paper:
    market: str
    kind: str
    side: int
    low: float
    high: float
    ts: float
    entry: float
    stop: float                                # distances
    cost: float
    end: float = 0.0
    move: float = 0.0
    how: str = "open"

    @property
    def r(self) -> float:
        return (self.move - self.cost) / (self.stop + self.cost)


def one(x: np.ndarray, z: Zone, side: int, wide: float) -> tuple[int, float] | None:
    """The minute of the entry and the stop price. `x` are the finished minutes of the day; `wide` is how much livelier the stock is than NIFTY."""
    h, l, c, o = x[:, 2], x[:, 3], x[:, 4], x[:, 1]  # noqa: E741
    edge = z.high if side > 0 else z.low
    far = l >= edge * (1 + AWAY * wide) if side > 0 else h <= edge * (1 - AWAY * wide)
    if not far.any():
        return None
    i = int(np.argmax(far))
    hit = l[i + 1:] <= edge if side > 0 else h[i + 1:] >= edge
    if not hit.any():
        return None
    j = i + 1 + int(np.argmax(hit))
    clock = (x[j, 0] + 19800) % 86400 / 60
    if not 560 <= clock <= 885:                                    # 9:20 AM to 2:45 PM
        return None
    before = None
    for q in range(j, j + 36, 3):
        if q + 2 >= len(x):
            return None                                            # this 3-minute candle is not finished
        hi, lo = float(h[q:q + 3].max()), float(l[q:q + 3].min())
        far_in = float(l[j:q + 3].min()) if side > 0 else float(h[j:q + 3].max())
        if before:
            if side * (edge - far_in) > THROUGH * wide * edge:
                return None                                        # went well through it: it did not hold
            e = float(c[q + 2])
            if (e > edge and e > before[0] and e > o[q]) if side > 0 else (e < edge and e < before[1] and e < o[q]):
                return q + 2, far_in * (1 - side * 1e-4)
        before = (hi, lo)
    return None


def end(p: Paper, x: np.ndarray, i: int, over: bool) -> None:
    """Stop, target of twice the stop, or 3:20 PM. In doubt within one minute it is the stop."""
    for t, _, h, l, c, *_ in x[i + 1:]:  # noqa: E741
        bad, good = (p.entry - l, h - p.entry) if p.side > 0 else (h - p.entry, p.entry - l)
        if bad >= p.stop:
            p.end, p.move, p.how = t + 60, -p.stop, "stop"
        elif good >= TARGET * p.stop:
            p.end, p.move, p.how = t + 60, TARGET * p.stop, "target"
        elif (t + 19800) % 86400 >= 919 * 60:
            p.end, p.move, p.how = t + 60, p.side * (c - p.entry), "time"
        else:
            continue
        return
    if over and len(x) > i + 1:                                    # a shorter market day
        p.end, p.move, p.how = x[-1, 0] + 60, p.side * (x[-1, 4] - p.entry), "time"


def run(candles: dict, first: date, now: float) -> list[Paper]:
    out: list[Paper] = []
    spread: dict[str, dict] = {}
    for k in (NIFTY, *STOCKS):
        if not candles.get(k):
            continue
        b = Busy(candles, k)
        by: dict[date, list] = {}
        for r in candles[k]:
            by.setdefault(ist_date(r[0]), []).append(r)
        day = {d: np.array(v, float) for d, v in by.items()}
        spread[k] = {d: float(x[:, 2].max() / x[:, 3].min() - 1) for d, x in day.items() if len(x) >= 300}
        for d in b.days:
            i = bisect_left(b.days, d)
            y = b.days[i - 1] if i else None
            if d < first or y not in b.zones:
                continue
            x, was = day[d], day[y]
            if abs(x[0, 1] / was[-1, 4] - 1) > 0.08:               # a split or bonus: yesterday's prices no longer fit
                continue
            same = [q for q in spread[k] if q < d and q in spread[NIFTY]]
            wide = float(np.clip(np.mean([spread[k][q] for q in same]) / np.mean([spread[NIFTY][q] for q in same]), 1, 4)) if same and k != NIFTY else 1.0
            lo, hi = float(was[:, 3].min()), float(was[:, 2].max())
            rng = np.random.default_rng(crc32(f"{k}{d}".encode()))
            half = 2.5 * STEP * lo
            zs = [("busy", z) for z in b.zones[y]] + [("random", Zone(m - half, m + half, False)) for m in rng.uniform(lo, hi, 4)]
            for name, z in zs:
                for side in (1, -1):
                    got = one(x, z, side, wide)
                    if not got:
                        continue
                    n, stop = got
                    e = float(x[n, 4])
                    if side * (e - stop) <= 0:
                        continue
                    left = side * (was[-1, 4] - (z.high if side > 0 else z.low)) / e
                    kind = "random" if name == "random" else "video" if b.way[y] == side and left > 0.001 * wide else "other"
                    p = Paper(k, kind, side, z.low, z.high, float(x[n, 0]) + 60, e, side * (e - stop), typical_cost(k, e))
                    end(p, x, n, ist_date(now) > d)
                    out.append(p)
    return sorted(out, key=lambda p: p.ts)


def told(ps: list[Paper], table) -> list[str]:
    rows = []
    for m, say in (("nifty", "NIFTY 50"), ("stocks", "50 stocks")):
        for kind, name in KIND.items():
            v = [p for p in ps if p.kind == kind and (p.market == NIFTY) == (m == "nifty")]
            d = [p for p in v if p.end]
            if v:
                rows.append([say, name, len(d), len(v) - len(d), *((f"{np.mean([p.r > 0 for p in d]):.0%}", f"{np.mean([p.move / p.stop for p in d]):+.2f}", f"{np.mean([p.r for p in d]):+.2f}") if d else ("", "", ""))])
    out = ["\n## The video's own trade, tested live", "",
           "Price returns to a price where much was traded the day before, a 3-minute candle closes back out of it, stop behind it, target twice the stop, closed by 3:20 PM. On paper, outside the account, on NIFTY and each of the 50 stocks. In units of the stop.", ""]
    if not rows:
        return [*out, "No trade of this kind yet.", ""]
    out.append(table(["Market", "Trade", "Finished", "Open", "Won", "Before costs", "After costs"], rows, (2, 3, 4, 5, 6)))
    d, z = ([p for p in ps if p.end and (p.kind == "random") == q] for q in (False, True))
    v = [p for p in d if p.kind == "video"]
    if len(v) < ENOUGH or len(z) < ENOUGH:
        say = f"Too few yet: {len(v)} finished trades as in the video, at least {ENOUGH} are needed."
    else:
        a, b = np.mean([p.r for p in v]), np.mean([p.r for p in z])
        say = f"As in the video {a:+.2f} after costs, at random prices {b:+.2f}. " + ("So far it earns its costs and beats random prices." if a > 0 and a > b else "So far this does not pass.")
    out += ["", f"**{say}** It becomes part of the system only if it passes after the week: a gain after costs, and better than random prices.", ""]
    n = [p for p in ps if p.market == NIFTY and p.kind != "random"]
    if n:
        out.append(table(["NIFTY", "Side", "Busy price", "In at", "Stop", "Target", "Ended"], [[ist(p.ts), "Buy" if p.side > 0 else "Sell", f"{price(p.low)} to {price(p.high)}", price(p.entry), price(p.entry - p.side * p.stop), price(p.entry + p.side * TARGET * p.stop),
                          f"{p.how}, {p.move:+.1f} points" if p.end else "open"] for p in reversed(n)], ()))
    return [*out, "Every one of these trades: [data/video-trades.csv](data/video-trades.csv)", ""]


def sheet(ps: list[Paper]) -> str:
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["india_time", "market", "kind", "side", "busy_low", "busy_high", "entry", "stop_distance", "cost", "ended", "how", "move", "result_after_costs"])
    for p in ps:
        w.writerow([ist(p.ts, "%Y-%m-%d %H:%M"), p.market, p.kind, "buy" if p.side > 0 else "sell", *(round(x, 2) for x in (p.low, p.high, p.entry, p.stop, p.cost)), ist(p.end, "%H:%M") if p.end else "", p.how, round(p.move, 2) if p.end else "", round(p.r, 2) if p.end else ""])
    return f.getvalue()
