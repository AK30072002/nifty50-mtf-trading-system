"""Questions worth answering before trusting any result."""
from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, replace

from ..config import Settings
from ..market.model import ClosedCandle, Side
from ..risk.costs import OPTIONS, round_trip
from ..risk.probability import bootstrap_mean, wilson
from ..signals.idea import Idea
from .backtest import Result


@dataclass(frozen=True, slots=True)
class Summary:
    name: str
    trades: int
    win_rate: float
    win_lo: float
    win_hi: float
    net: float           # average rupees per trade after costs
    net_lo: float
    net_hi: float
    r: float
    r_lo: float
    r_hi: float
    profit_factor: float
    drawdown: float

    @property
    def verdict(self) -> str:
        if self.trades < 100:
            return "too few trades to judge"
        if self.net_lo > 0:
            return "profitable after costs in this data"
        if self.net_hi < 0:
            return "loses money after costs"
        return "cannot tell apart from zero"


def summarise(name: str, trades) -> Summary:
    n = len(trades)
    w = sum(t.net > 0 for t in trades)
    up, down = sum(t.net for t in trades if t.net > 0), -sum(t.net for t in trades if t.net < 0)
    eq = peak = dd = 0.0
    for t in trades:
        eq += t.net
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return Summary(name, n, w / n if n else 0.0, *wilson(w, n), *bootstrap_mean([t.net for t in trades]),
                   *bootstrap_mean([t.r for t in trades]), up / down if down else float("inf"), dd)


def by_strategy(res: Result) -> list[Summary]:
    d = defaultdict(list)
    for t in res.trades:
        d[t.strategy].append(t)
    return [summarise(k, v) for k, v in sorted(d.items())] + [summarise("all together", res.trades)]


@dataclass(frozen=True, slots=True)
class TargetRow:
    target_r: float
    trades: int
    win_rate: float
    break_even: float    # win rate needed to cover costs
    net_r: float         # average result after costs, in multiples of risk


def tradeoff(candles: list[ClosedCandle], ideas: list[Idea], delta: float = 0.5, premium: float = 150.0, lot: int = 65,
             slippage: float = 0.5, targets=(0.1, 0.15, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0), horizon: int = 240) -> list[TargetRow]:
    """The same entries and stops with different target sizes: what a high win rate costs."""
    at = {c.start: i for i, c in enumerate(candles)}
    cost = (round_trip(premium, premium, lot, OPTIONS) / lot + 2 * slippage) / delta  # index points
    rows = []
    for k in targets:
        wins, total, n = 0, 0.0, 0
        for idea in ideas:
            i = at.get(idea.created)
            if i is None:
                continue
            s, entry = idea.side, candles[i].open
            risk = s * (entry - idea.stop)
            if risk < max(1.0, 0.5 * idea.atr):
                continue
            tgt, last, r = entry + s * k * risk, candles[i], None
            for c in candles[i:i + horizon]:
                if c.start - last.start > 3600:
                    break  # the day ended
                last = c
                if s * ((c.low if s > 0 else c.high) - idea.stop) <= 0:
                    r = -1.0
                    break
                if s * ((c.high if s > 0 else c.low) - tgt) >= 0:
                    r = k
                    break
            if r is None:
                r = s * (last.close - entry) / risk
            net = r - cost / risk
            n, wins, total = n + 1, wins + (net > 0), total + net
        if n:
            c_r = cost / (sum(max(1.0, i.risk) for i in ideas) / len(ideas))
            rows.append(TargetRow(k, n, wins / n, min(1.0, (1 + c_r) / (1 + k)), total / n))
    return rows


def coin_flip(candles: list[ClosedCandle], ideas: list[Idea], seed: int = 1) -> list[Idea]:
    """Same times and stop sizes, random direction. A strategy that cannot beat this has no edge."""
    rng = random.Random(seed)
    out = []
    for i in ideas:
        s = Side(rng.choice((1, -1)))
        out.append(replace(i, side=s, stop=i.entry - s * i.risk, target=i.entry + s * i.reward, reasons=("random direction",)))
    return out


def walk_forward(candles: list[ClosedCandle], cfg: Settings, run, train_days: int = 120, test_days: int = 40,
                 choices=(1.5, 2.0, 2.5, 3.0)) -> list[dict]:
    """Chooses the reward-to-risk floor on one stretch and scores it only on the next, unseen one."""
    days: dict[int, list[ClosedCandle]] = {}
    for c in candles:
        days.setdefault((c.start + 19800) // 86400, []).append(c)
    keys = sorted(days)
    out, i = [], 0
    while i + train_days + test_days <= len(keys):
        train = [c for k in keys[i:i + train_days] for c in days[k]]
        both = [c for k in keys[i:i + train_days + test_days] for c in days[k]]
        cut = days[keys[i + train_days]][0].start
        best = max(choices, key=lambda m: sum(t.net for t in run(train, replace(cfg, min_ratio=m)).trades))
        test = [t for t in run(both, replace(cfg, min_ratio=best)).trades if t.entry_ts >= cut]
        out.append(dict(start=cut, min_ratio=best, summary=summarise("unseen", test)))
        i += test_days
    return out
