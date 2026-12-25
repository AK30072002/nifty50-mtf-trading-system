"""Runs history through the live pipeline and desk, one closed 1-minute candle at a time."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ..config import Settings
from ..market.model import ClosedCandle
from ..signals.idea import Idea
from ..signals.pipeline import SymbolPipeline
from ..trade.desk import Desk, Trade
from ..trade.pricing import ModelOptions, OptionSource
from ..trade.runner import Runner


@dataclass(slots=True)
class Result:
    trades: list[Trade]
    ideas: list[Idea]
    skipped: dict[str, int]
    days: int
    capital: float


def run(candles: Iterable[ClosedCandle], cfg: Settings, options: OptionSource | None = None,
        symbol: str = "NIFTY", unlimited: bool = True, breadth=None) -> Result:
    """unlimited=True refills the account each day, so one bad stretch does not end the test early.

    breadth is an optional record of 50-stock agreement with an at(ts) method, such as BreadthHistory.
    The closing auction is left out: it needs futures prices after 3:30 PM, which index history lacks.
    """
    pipe = SymbolPipeline(symbol, "CASH", tuple(s for s in cfg.strategies if s != "closing_auction"), cfg.min_ratio,
                          rewards=cfg.rewards)
    desk = Desk(cfg, options or ModelOptions(cfg.model_iv), breadth=breadth, final_check=lambda _s, side: pipe.confirm.final_check(side))
    runner = Runner(pipe, desk)
    ideas: list[Idea] = []
    day, days, c = None, 0, None
    for c in candles:
        d = (c.start + 19800) // 86400
        if d != day:
            day, days = d, days + 1
            if unlimited:
                desk.cash = cfg.risk.capital
        if breadth is not None:
            breadth.at(c.start)
        ideas += runner.minute(c)
    if c is not None:
        desk.close_all({symbol: c.close}, c.end, "end of data")
    return Result(desk.trades, ideas, desk.skipped, days, cfg.risk.capital)
