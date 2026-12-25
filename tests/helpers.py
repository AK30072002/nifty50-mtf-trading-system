import random
from datetime import date

from n50.market.clock import hours_for, next_trading_day
from n50.market.model import ClosedCandle


def random_days(seed, days, start=date(2025, 1, 1), sd=0.00016, px=25000.0):
    """Closed 1-minute candles from a price with no pattern in it."""
    rng, d, out = random.Random(seed), start, []
    for _ in range(days):
        d = next_trading_day(d)
        h = hours_for(d)
        px *= 1 + rng.gauss(0, 0.003)
        for m in range(h.open, h.cash_close, 60):
            o = hi = lo = px
            for _ in range(6):
                px *= 1 + rng.gauss(0, sd)
                hi, lo = max(hi, px), min(lo, px)
            out.append(ClosedCandle("NIFTY", "1m", m, m + 60, o, hi, lo, px))
    return out
