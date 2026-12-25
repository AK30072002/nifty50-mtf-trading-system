"""Core data types.

RunningCandle and ClosedCandle are deliberately separate types. Everything that can
approve a trade takes ClosedCandle and refuses anything else.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Side(IntEnum):
    LONG = 1
    SHORT = -1

    @property
    def opposite(self) -> "Side":
        return Side(-self.value)


@dataclass(frozen=True, slots=True)
class Timeframe:
    label: str
    minutes: int  # 0 for daily and weekly
    rank: int


TIMEFRAMES: tuple[Timeframe, ...] = (
    Timeframe("1m", 1, 0),
    Timeframe("3m", 3, 1),
    Timeframe("5m", 5, 2),
    Timeframe("10m", 10, 3),
    Timeframe("15m", 15, 4),
    Timeframe("30m", 30, 5),
    Timeframe("1h", 60, 6),
    Timeframe("4h", 240, 7),
    Timeframe("1D", 0, 8),
    Timeframe("1W", 0, 9),
)
TF = {t.label: t for t in TIMEFRAMES}


@dataclass(frozen=True, slots=True)
class Tick:
    symbol: str
    ts: float  # exchange time, epoch seconds
    price: float
    volume_total: float | None = None  # volume traded so far today
    qty: float | None = None
    bid: float | None = None
    ask: float | None = None
    oi: float | None = None
    recv_ts: float | None = None  # when this machine saw it
    vwap: float | None = None       # the exchange's average traded price for the day
    buy_orders: float | None = None   # quantity waiting to buy across the whole book
    sell_orders: float | None = None
    prev_close: float | None = None


@dataclass(frozen=True, slots=True)
class ClosedCandle:
    symbol: str
    tf: str
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    oi: float | None = None
    short: bool = False  # cut off by the end of the session

    @property
    def range(self) -> float:
        return self.high - self.low

    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def bullish(self) -> bool:
        return self.close > self.open

    @property
    def bearish(self) -> bool:
        return self.close < self.open


@dataclass(slots=True)
class RunningCandle:
    """A candle that is still forming. Its values change until `end`."""

    symbol: str
    tf: str
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    oi: float | None = None
    short: bool = False

    def update(self, price: float, volume: float = 0.0, oi: float | None = None) -> None:
        if price > self.high:
            self.high = price
        if price < self.low:
            self.low = price
        self.close = price
        self.volume += volume
        if oi is not None:
            self.oi = oi

    def absorb(self, c: ClosedCandle) -> None:
        if c.high > self.high:
            self.high = c.high
        if c.low < self.low:
            self.low = c.low
        self.close = c.close
        self.volume += c.volume
        if c.oi is not None:
            self.oi = c.oi

    def freeze(self) -> ClosedCandle:
        return ClosedCandle(self.symbol, self.tf, self.start, self.end, self.open, self.high,
                            self.low, self.close, self.volume, self.oi, self.short)


class RunningCandleError(TypeError):
    """Raised when a running candle reaches code that may only use closed candles."""


def require_closed(c: object) -> ClosedCandle:
    if type(c) is not ClosedCandle:
        raise RunningCandleError(f"signals need a ClosedCandle, got {type(c).__name__}")
    return c  # type: ignore[return-value]
