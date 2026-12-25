"""Keeps every request under the broker's published limits, across all threads."""
from __future__ import annotations

import threading
import time
from collections import deque


class RateLimiter:
    """Allows at most n calls in any window, for several windows at once.

    reserve keeps part of the allowance free for urgent calls such as exits.
    """

    def __init__(self, *limits: tuple[int, float], reserve: float = 0.0, now=time.monotonic, sleep=time.sleep):
        self.limits = limits
        self.reserve = reserve
        self._now, self._sleep = now, sleep
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()
        self._longest = max(w for _, w in limits)
        self._blocked_until = 0.0

    def _wait(self, urgent: bool) -> float:
        t = self._now()
        while self._calls and self._calls[0] <= t - self._longest:
            self._calls.popleft()
        wait = self._blocked_until - t
        for n, w in self.limits:
            cap = n if urgent else max(1, int(n * (1 - self.reserve)))
            recent = [c for c in self._calls if c > t - w]
            if len(recent) >= cap:
                wait = max(wait, recent[-cap] + w - t)
        return wait

    def acquire(self, urgent: bool = False, timeout: float | None = None) -> bool:
        end = None if timeout is None else self._now() + timeout
        while True:
            with self._lock:
                wait = self._wait(urgent)
                if wait <= 0:
                    self._calls.append(self._now())
                    return True
            if end is not None and self._now() + wait > end:
                return False
            self._sleep(min(wait, 1.0) + 0.001)

    def back_off(self, seconds: float) -> None:
        """Called when the broker says we are too fast anyway."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._now() + seconds)


def groww_limits() -> dict[str, RateLimiter]:
    """Groww's published limits by request group."""
    return {
        "orders": RateLimiter((10, 1), (250, 60), reserve=0.2),
        "live": RateLimiter((10, 1), (300, 60), reserve=0.1),
        "other": RateLimiter((20, 1), (500, 60)),
        "token": RateLimiter((150, 86400)),
    }
