"""What the rest of the system may ask of a broker. Nothing outside this folder imports a broker's SDK."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, Protocol

from ..context.options import Contract
from ..market.model import ClosedCandle, Tick


class BrokerError(RuntimeError):
    pass


class OutcomeUnknown(BrokerError):
    """The request may or may not have reached the exchange. Look before sending anything again."""


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    ts: float
    price: float
    volume: float | None = None
    qty: float | None = None
    bid: float | None = None
    ask: float | None = None
    oi: float | None = None
    oi_prev: float | None = None


class MarketData(Protocol):
    def quote(self, symbol: str) -> Quote: ...
    def candles(self, symbol: str, minutes: int, start: float, end: float) -> list[ClosedCandle]: ...
    def option_chain(self, underlying: str, expiry: date) -> list[Contract]: ...
    def expiries(self, underlying: str) -> list[date]: ...
    def stream(self, symbols: list[str], on_tick: Callable[[Tick], None]) -> None: ...
    def stop(self) -> None: ...


class Orders(Protocol):
    def buy(self, contract: Contract, qty: int, limit: float, ref: str) -> "Fill": ...
    def sell(self, contract: Contract, qty: int, limit: float | None, ref: str) -> "Fill": ...
    def protect(self, contract: Contract, qty: int, stop: float, target: float, ref: str) -> str: ...
    def cancel_protection(self, order_id: str) -> None: ...
    def positions(self) -> dict[str, int]: ...


@dataclass(frozen=True, slots=True)
class Fill:
    order_id: str
    qty: int
    price: float
    status: str
