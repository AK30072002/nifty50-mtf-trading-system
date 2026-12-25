"""Measures how often each timeframe's own signals reach target before stop."""
from __future__ import annotations

from ..market.model import ClosedCandle
from ..signals.timeframe import TimeframeSignal


class SignalScorer:
    def __init__(self) -> None:
        self.wins: dict[str, int] = {}
        self.losses: dict[str, int] = {}
        self._active: dict[str, list] = {}   # tf -> [signal, entered]

    def on_minute(self, c: ClosedCandle, signals: dict[str, TimeframeSignal]) -> None:
        """Call with a closed 1-minute candle and the signals known after it closed."""
        for tf, a in list(self._active.items()):
            sig, entered = a
            now = signals.get(tf)
            if not entered and now and now.asof > sig.asof and now.status != "confirmed":
                del self._active[tf]  # cancelled before price reached the entry
                continue
            s = sig.side
            near = max(sig.entry) if s > 0 else min(sig.entry)
            bad, good = (c.low, c.high) if s > 0 else (c.high, c.low)
            if not entered:
                if s * (good - sig.target) >= 0 and s * (bad - near) > 0:
                    del self._active[tf]
                    continue
                if s * (bad - near) > 0:
                    continue
                a[1] = True
                if s * (bad - sig.stop) <= 0:
                    self._done(tf, False)
                continue  # the order inside the entry candle is unknown, so a target in it does not count
            if s * (bad - sig.stop) <= 0:
                self._done(tf, False)
            elif s * (good - sig.target) >= 0:
                self._done(tf, True)
        for tf, sig in signals.items():
            if sig.asof == c.end and sig.status == "confirmed" and sig.side and not self._active.get(tf, [0, False])[1]:
                if sig.side * (sig.close - sig.stop) > 0 and sig.side * (sig.target - sig.close) > 0:
                    self._active[tf] = [sig, False]

    def _done(self, tf: str, win: bool) -> None:
        d = self.wins if win else self.losses
        d[tf] = d.get(tf, 0) + 1
        del self._active[tf]

    def rate(self, tf: str, need: int = 30) -> tuple[float | None, int]:
        n = self.wins.get(tf, 0) + self.losses.get(tf, 0)
        return (self.wins.get(tf, 0) / n if n >= need else None), n
