"""Live orders stay locked until paper results pass every line below."""
from __future__ import annotations

from dataclasses import dataclass

from ..config import Gate


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    have: str
    need: str
    passed: bool


def evaluate(trades: list[dict], capital: float, g: Gate) -> list[Check]:
    """trades: closed paper trades, oldest first, each with net, day and paper_only."""
    t = [x for x in trades if not x.get("paper_only")]
    n = len(t)
    wins = sum(x["net"] > 0 for x in t)
    up, down = sum(x["net"] for x in t if x["net"] > 0), -sum(x["net"] for x in t if x["net"] < 0)
    peak = eq = dd = 0.0
    for x in t:
        eq += x["net"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    days = len({x["day"] for x in t})
    rate = wins / n if n else 0.0
    pf = up / down if down else (float("inf") if up else 0.0)
    return [
        Check("Winning trades", f"{rate:.0%} ({wins} of {n})", f"{g.win_rate:.0%}", n > 0 and rate >= g.win_rate),
        Check("Closed paper trades", str(n), str(g.min_trades), n >= g.min_trades),
        Check("Trading days", str(days), str(g.min_days), days >= g.min_days),
        Check("Profit earned per ₹1 lost", "no losses" if pf == float("inf") else f"{pf:.2f}",
              f"{g.min_profit_factor:.2f}", pf >= g.min_profit_factor),
        Check("Deepest fall in capital", f"{dd / capital:.0%}", f"under {g.max_drawdown_share:.0%}",
              n > 0 and dd / capital <= g.max_drawdown_share),
    ]


class LivePermit:
    """Only this object can unlock live orders, and only issue() can make one."""

    __slots__ = ("_ok",)

    def __init__(self, _token: object):
        if _token is not _KEY:
            raise PermissionError("live trading is locked")
        self._ok = True


_KEY = object()


def issue(checks: list[Check], enabled_in_env: bool) -> LivePermit:
    failed = [c.name for c in checks if not c.passed]
    if failed:
        raise PermissionError("live trading is locked; not yet passed: " + ", ".join(failed))
    if not enabled_in_env:
        raise PermissionError("live trading is locked; set TRADING_MODE=live and LIVE_ORDERS_ENABLED=true in .env to turn it on")
    return LivePermit(_KEY)
