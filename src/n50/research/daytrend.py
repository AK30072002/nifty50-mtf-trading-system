"""Tests the day-trend setup on old minutes, through the same signal, forecast, contract choice and desk as live."""
from __future__ import annotations

from dataclasses import replace

from ..config import Settings
from ..context.volatility import VolForecast
from ..market.clock import ist_date
from ..market.model import ClosedCandle
from ..signals.live import DayTrend
from ..signals.pipeline import SymbolPipeline
from ..trade.desk import Desk, Trade
from .history import VixOptions, blocks


def run(nifty: list[ClosedCandle], future: list[ClosedCandle], vix: list[ClosedCandle], cfg: Settings, ratio: float = 0.92, warm_days: int = 30,
        clock: str = "trading") -> list[Trade]:
    """The account is refilled every day, so that one bad stretch does not end the test early."""
    cfg = replace(cfg, strategies=("day_trend",))
    fut, out = {c.start: c for c in future}, []
    options = VixOptions(vix, ratio, clock=clock)
    fear = {c.end: c.close for c in vix}
    for cut, part in blocks(nifty, warm_days=warm_days):
        pipe, vol, rule = SymbolPipeline("NIFTY", "CASH", ()), VolForecast(), DayTrend()
        now = [0.0, None]     # time, India VIX

        def opened(kind: str, _data: dict) -> None:
            if kind == "open":
                rule.traded = ist_date(now[0])

        desk = Desk(cfg, options, forecast=lambda _s, a, b: vol.move(a, b, now[1]), on_event=opened)
        day, money, volume = None, 0.0, 0.0
        for c in part:
            d = ist_date(c.start)
            if d != day:
                day, money, volume = d, 0.0, 0.0
                desk.cash = cfg.risk.capital
            now[0] = c.start
            desk.on_minute("NIFTY", c.open, c.high, c.low, c.close, c.start, c.end)
            pipe.minute(c)
            vol.minute(c)
            now[0], now[1] = c.end, fear.get(c.end, now[1])
            f = fut.get(c.start)
            if f is None:
                continue
            money, volume = money + (f.high + f.low + f.close) / 3 * f.volume, volume + f.volume
            five = pipe.engines["5m"]
            if c.end < cut or not volume or not five.candles or now[1] is None:
                continue
            trends = tuple(e.signal.trend if (e := pipe.engines[k]).signal else None for k in ("5m", "15m", "1h"))
            scale = c.close / f.close   # the index may be scaled to today's level; the future is not
            idea = rule.look(c.end, c.close, five.atr, (f.close - money / volume) * scale, trends, pipe.levels.minutes, five.candles[-1].end)
            if idea:
                desk.submit(idea, c.end)
        desk.close_all({"NIFTY": part[-1].close}, part[-1].end, "end of data")
        out += [t for t in desk.trades if t.entry_ts >= cut]
    return out
