"""Is price going somewhere, or only up and down? Asked on the live price, before a trade.

fast        it has left the range of the last hour and a half and keeps going      trade with it
moving      the last hour went one way more than chance usually does                trade with it
sideways    it is inside its range and gets nowhere                                 wait
unclear     none of these                                                           wait

On NIFTY from 2011 to 2023, trades with the averages did no better than the opposite trades while price was sideways, in 23,000 cases. With a
market that had been moving one way for an hour they made 8 to 16 points each before costs, and won only 25% to 30% of the time.
"""
from __future__ import annotations

from dataclasses import dataclass

STRAIGHT = 0.30      # net move over ground covered in 60 minutes; aimless steps give 0.13 on average
NOWHERE = 0.20
QUICK = 0.50         # the same over 15 minutes; aimless steps give 0.26 on average
SAYS = {"fast": "running {}", "moving": "moving {}", "sideways": "sideways, waiting", "unclear": "no clear direction, waiting"}


@dataclass(frozen=True, slots=True)
class Pace:
    state: str
    side: int            # +1 or -1 if it goes somewhere, else 0
    low: float           # today's range: up to 90 minutes, without the last ten
    high: float
    straight: float
    quick: float
    net15: float         # in average 5-minute ranges
    out: float           # how far outside the range, in average 5-minute ranges; 0 inside
    since: int           # minutes in a row outside, this one included
    lined_up: int        # price, 5 minutes ago and 20 minutes ago in one line: +1 up, -1 down

    def runs(self, side: int) -> bool:
        return self.side == side

    def edge(self, price: float, side: int) -> bool:
        """At the end of the range that a trade back into it would start from?"""
        return (price - self.low if side > 0 else self.high - price) <= 0.25 * (self.high - self.low)

    @property
    def text(self) -> str:
        return SAYS[self.state].format("up" if self.side > 0 else "down")


def _straight(p: list[float]) -> float:
    ground = sum(abs(b - a) for a, b in zip(p, p[1:]))
    return abs(p[-1] - p[0]) / ground if ground else 0.0


def pace(today: list, price: float, atr5: float | None) -> Pace | None:
    """today: the finished minutes since the open. None in the first half hour."""
    if len(today) < 30 or not atr5:
        return None
    box = today[-100:-10]
    low, high = min(c.low for c in box), max(c.high for c in box)
    p = [c.close for c in today[-60:]] + [price]
    s60, s15, n15 = _straight(p), _straight(p[-16:]), (price - p[-16]) / atr5
    out = (price - high) / atr5 if price > high else (price - low) / atr5 if price < low else 0.0
    way, since = 1 if out > 0 else -1, 0
    for c in reversed(p):
        if way * (c - (high if way > 0 else low)) <= 0:
            break
        since += 1
    if abs(out) >= 0.25 and s15 >= QUICK and n15 * way >= 1.2:
        state, side = "fast", way
    elif s60 >= STRAIGHT and (price - p[0]) * n15 >= 0:
        state, side = "moving", 1 if price > p[0] else -1
    elif s60 < NOWHERE and abs(out) < 0.25:
        state, side = "sideways", 0
    else:
        state, side = "unclear", 0
    a, b = p[-6], p[-21]
    return Pace(state, side, low, high, s60, s15, n15, out, since, 1 if price > a > b else -1 if price < a < b else 0)
