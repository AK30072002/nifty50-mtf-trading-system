"""Names, hours and numbers of this market."""
from __future__ import annotations

import time

from n50.market.clock import hours_for, ist_date, to_ist
from n50.market.universe import members

SETUPS = {"swing": "15m setup, 5m entry", "step_scalp": "5m setup, 1m entry", "pullback": "Small trade in a pullback", "day_trend": "Day trend", "momentum": "Momentum", "stock_block": "Large orders in a stock",
          "order_flow": "Order flow", "mtf": "1-hour setup confirmed on 5m", "failed_breakout": "Failed breakout", "value_area_break": "Break of the value area", "opening_range": "Opening range", "scalp": "Quick scalp",
          "closing_auction": "Closing auction"}
STEPS = ("swing", "step_scalp", "pullback")                    # these climb down the timeframes and need a clear reason
BASE = (*STEPS, "day_trend", "momentum", "stock_block")        # these may trade; the others are only followed
HOLD = {"step_scalp": 5400, "pullback": 3600, "scalp": 1800}
NIFTY = "NIFTY"
STOCKS = {m.symbol: m for m in members(ist_date(time.time()))}


def ist(ts: float, form: str = "%d %b %H:%M") -> str:
    return to_ist(ts).strftime(form)


def rs(x: float | None, sign: bool = True) -> str:
    return "" if x is None else ("+" if x > 0 and sign else "−" if x < 0 else "") + f"₹{abs(x):,.0f}"


def close_of(ts: float) -> float:
    return float(hours_for(ist_date(ts)).cash_close)


def price(x: float) -> str:
    return f"{x:,.2f}"


def far(x: float, k: str) -> str:
    return f"{abs(x):,.1f} points" if k == NIFTY else f"₹{abs(x):,.2f}"


def group(k: str) -> str:
    return "nifty" if k == NIFTY else "stocks"


def full(k: str) -> str:
    return "NIFTY" if k == NIFTY else STOCKS[k].name if k in STOCKS else k
