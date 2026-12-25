"""Made-up prices for the demo and for tests. Nothing here resembles real market behaviour closely."""
from __future__ import annotations

import math
import random
from datetime import date
from typing import Iterator

from ..market.clock import hours_for, next_trading_day, prev_trading_day
from ..market.model import ClosedCandle, Tick
from ..market.universe import members


class SimMarket:
    def __init__(self, first_live_day: date, seed: int = 5, nifty_days: int = 90, stock_days: int = 12):
        self.rng = random.Random(seed)
        self.day = first_live_day
        self.members = members(first_live_day)
        self.nifty_days, self.stock_days = nifty_days, stock_days
        self.level = {"NIFTY": 25000.0}
        for m in self.members:
            self.level[m.symbol] = float(round(self.rng.lognormvariate(7.2, 0.8), 1))
        self.beta = {m.symbol: self.rng.uniform(0.6, 1.4) for m in self.members}
        self.vol = 1.0
        self.volume = {s: 0.0 for s in list(self.level) + ["NIFTY-FUT"]}

    def _factor(self, frac: float, sd: float) -> float:
        self.vol += 0.02 * (1 - self.vol) + self.rng.gauss(0, 0.05)
        self.vol = min(3.0, max(0.4, self.vol))
        u_shape = 1.35 - 1.4 * frac * (1 - frac) * 2
        return self.rng.gauss(0, sd) * self.vol * u_shape

    def history(self) -> dict[str, list[ClosedCandle]]:
        days, d = [], self.day
        for _ in range(self.nifty_days):
            d = prev_trading_day(d)
            days.append(d)
        out: dict[str, list[ClosedCandle]] = {s: [] for s in self.level}
        for n, d in enumerate(reversed(days)):
            h = hours_for(d)
            with_stocks = n >= self.nifty_days - self.stock_days
            gap = self.rng.gauss(0, 0.003)
            for s in self.level:
                self.level[s] *= 1 + gap * self.beta.get(s, 1.0)
            for t in range(h.open, h.cash_close, 60):
                f = [self._factor((t - h.open) / 22500, 0.00019) for _ in range(4)]
                self._bar(out["NIFTY"], "NIFTY", t, f, 0)
                if with_stocks:
                    for m in self.members:
                        b = self.beta[m.symbol]
                        self._bar(out[m.symbol], m.symbol, t, [b * x + self.rng.gauss(0, 0.0003) for x in f],
                                  self.rng.randint(500, 9000))
        return out

    def _bar(self, out, s, t, moves, v) -> None:
        p = o = hi = lo = self.level[s]
        for m in moves:
            p *= 1 + m
            hi, lo = max(hi, p), min(lo, p)
        self.level[s] = p
        out.append(ClosedCandle(s, "1m", t, t + 60, round(o, 2), round(hi, 2), round(lo, 2), round(p, 2), v))

    def ticks(self, step: int = 5) -> Iterator[list[Tick]]:
        """One batch every `step` seconds of made-up time, day after day."""
        d = self.day
        while True:
            h = hours_for(d)
            self.volume = dict.fromkeys(self.volume, 0.0)
            gap = self.rng.gauss(0, 0.003)
            for s in self.level:
                self.level[s] *= 1 + gap * self.beta.get(s, 1.0)
            for t in range(h.open, h.fno_close, step):
                f = self._factor(min(1, (t - h.open) / 22500), 0.00019 * math.sqrt(step / 15))
                batch = []
                self.level["NIFTY"] *= 1 + f
                spot = self.level["NIFTY"]
                if t < h.cash_close:
                    batch.append(Tick("NIFTY", t, round(spot, 2), recv_ts=t))
                    for m in self.members:
                        self.level[m.symbol] *= 1 + self.beta[m.symbol] * f + self.rng.gauss(0, 0.0003 * math.sqrt(step / 15))
                        self.volume[m.symbol] += self.rng.randint(50, 900)
                        batch.append(Tick(m.symbol, t, round(self.level[m.symbol], 2), self.volume[m.symbol], recv_ts=t))
                q = 65 * (1 + int(self.rng.paretovariate(1.3)))
                q = min(q, 65 * 400)
                self.volume["NIFTY-FUT"] += q
                fut = round((spot + 40) / 0.1) * 0.1
                buy = self.rng.random() < 0.5 + 900 * f
                bid, ask = fut - 0.5, fut + 0.5
                batch.append(Tick("NIFTY-FUT", t, ask if buy else bid, self.volume["NIFTY-FUT"], q, bid, ask, recv_ts=t))
                yield batch
            d = next_trading_day(d)
            self.day = d
