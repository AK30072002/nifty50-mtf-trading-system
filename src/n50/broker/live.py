"""Real orders. Cannot be created without a LivePermit, and asks before every entry."""
from __future__ import annotations

import logging
import time
from typing import Callable

from ..context.options import YEAR, black_scholes
from ..risk.gate import LivePermit
from .base import BrokerError, Orders, OutcomeUnknown

log = logging.getLogger("n50.live")


class LiveBroker:
    def __init__(self, orders: Orders, permit: LivePermit, approve: Callable[[object], bool],
                 quote: Callable[[object], tuple[float, float]], alert: Callable[[str], None] = log.error):
        if not isinstance(permit, LivePermit):
            raise PermissionError("live trading is locked")
        self.orders, self.approve, self.quote, self.alert = orders, approve, quote, alert
        self.broken: str | None = None  # set when a sale fails; the engine stops trading

    def _premium_at(self, p, spot: float) -> float:
        c = p.contract
        t = max((c.expiry - p.entry_ts) / YEAR, 1e-6)
        iv = c.iv or 0.15
        now = black_scholes(p.entry_spot, c.strike, t, 0.06, iv, c.call).price
        then = black_scholes(spot, c.strike, t, 0.06, iv, c.call).price
        return max(0.05, p.premium_in + then - now)

    def enter(self, p) -> bool:
        if not self.approve(p):
            return False
        tag = f"n50-{int(time.time()) % 10**8:08d}"
        f = self.orders.buy(p.contract, p.qty, p.premium_in, tag + "-b")
        if f.qty == 0:
            return False
        p.qty, p.premium_in = f.qty, f.price or p.premium_in  # a part fill is kept and protected at its real size
        p.order = {"entry": f.order_id, "tag": tag}
        try:
            # The desk exits on the index level. This pair sits slightly wider, as a backup.
            stop = self._premium_at(p, p.idea.stop) * 0.93
            target = self._premium_at(p, p.idea.target) * 1.10
            p.order["protection"] = self.orders.protect(p.contract, p.qty, stop, target, tag + "-p")
        except OutcomeUnknown:
            self.alert(f"{p.contract.symbol}: cannot confirm that Groww holds the stop. Check your Groww orders now.")
        except BrokerError as e:
            self.alert(f"{p.contract.symbol}: Groww refused the stop ({e}). Selling the position.")
            p.exit_reason = "no protection at the broker"
        return True

    def exit(self, p, reason: str) -> float | None:
        if p.order.get("protection"):
            try:
                self.orders.cancel_protection(p.order["protection"])
            except BrokerError as e:
                log.warning("could not cancel protection: %s", e)
        sold = value = 0.0
        held = float(p.qty)
        try:
            # The backup may have sold already, so sell only what is really still held.
            held = min(p.qty, max(0, self.orders.positions().get(p.contract.symbol, 0)))
            for n in range(4):
                if held <= 0:
                    break
                bid, _ = self.quote(p.contract)
                f = self.orders.sell(p.contract, int(held), bid * (0.99 - 0.02 * n), f"{p.order['tag']}-s{n}")
                sold += f.qty
                value += f.qty * f.price
                held -= f.qty
        except BrokerError as e:
            log.error("exit failed: %s", e)
        if held > 0:
            self.broken = f"{p.contract.symbol}: {held:.0f} units may still be open. Sell them in the Groww app now."
            self.alert(self.broken)
        return value / sold if sold else None
