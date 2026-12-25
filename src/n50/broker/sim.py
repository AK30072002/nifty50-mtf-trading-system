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
    def __init__(self, first_live_day: date, seed: int = 5, nifty_days: int = 90, stock_days: int = 12, edge: float = 0.0):
        """edge 0 means order flow says nothing about the future, so an honest system should find nothing.
        Tests raise it to check that the system does find a real effect."""
        self.edge = edge
        self.lean = 0.0                                   # whole-market buying (+) or selling (-)
        self.rng = random.Random(seed)
        self.day = first_live_day
        self.members = members(first_live_day)
        self.nifty_days, self.stock_days = nifty_days, stock_days
        self.level = {"NIFTY": 25000.0}
        for m in self.members:
            self.level[m.symbol] = float(round(self.rng.lognormvariate(7.2, 0.8), 1))
        self.beta = {m.symbol: self.rng.uniform(0.6, 1.4) for m in self.members}
        self.vol = 1.0
        self.own = {m.symbol: 0.0 for m in self.members}  # each stock's own buying or selling
        self.burst = {m.symbol: 0 for m in self.members}  # seconds left in a burst of large orders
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
        d, rng = self.day, self.rng
        keep = 0.5 ** (step / 150)             # buying or selling pressure halves in two and a half minutes
        fresh = math.sqrt(1 - keep * keep)
        while True:
            h = hours_for(d)
            self.volume = dict.fromkeys(self.volume, 0.0)
            money = dict.fromkeys(self.volume, 0.0)
            close = dict(self.level)
            gap = rng.gauss(0, 0.003)
            for s in self.level:
                self.level[s] *= 1 + gap * self.beta.get(s, 1.0)
            for t in range(h.open, h.fno_close, step):
                sd = 0.00019 * math.sqrt(step / 15)
                new = rng.gauss(0, 1)
                self.lean = keep * self.lean + fresh * new
                # Fresh orders move the price now. Only `edge` lets older pressure move it later.
                f = 0.8 * self._factor(min(1, (t - h.open) / 22500), sd) + 0.6 * sd * new + self.edge * sd * self.lean
                batch = []
                self.level["NIFTY"] *= 1 + f
                spot = self.level["NIFTY"]
                if t < h.cash_close:
                    batch.append(Tick("NIFTY", t, round(spot, 2), recv_ts=t, prev_close=close["NIFTY"]))
                    for m in self.members:
                        s = m.symbol
                        n2 = rng.gauss(0, 1)
                        if not self.burst[s] and rng.random() < step / 9000:
                            self.burst[s], self.own[s] = rng.choice((60, 90, 120)), rng.choice((-3.0, 3.0))
                        on = self.burst[s] > 0
                        self.burst[s] = max(0, self.burst[s] - step)
                        self.own[s] = self.own[s] if on else keep * self.own[s] + fresh * n2
                        push = self.lean + self.own[s]
                        self.level[s] *= 1 + self.beta[s] * f + 0.0003 * math.sqrt(step / 15) * (0.8 * rng.gauss(0, 1) + 0.6 * n2 + self.edge * self.own[s])
                        p = self.level[s]
                        half = max(0.05, round(p * 0.0001 / 0.05) * 0.05)
                        mid = round(p / 0.05) * 0.05
                        q = rng.randint(40, 750) * step / 5 * (6 if on else 1)
                        self.volume[s] += q
                        buy = rng.random() < 0.5 + 0.35 * math.tanh(push)
                        px = round(mid + (half if buy else -half), 2)
                        money[s] += q * px
                        wait = 0.25 * math.tanh(0.5 * push + rng.gauss(0, 0.8))
                        batch.append(Tick(s, t, px, self.volume[s], q, round(mid - half, 2), round(mid + half, 2), recv_ts=t, vwap=money[s] / self.volume[s],
                                          buy_orders=2e5 * (1 + wait), sell_orders=2e5 * (1 - wait), prev_close=close[s]))
                q = min(65 * 400, 65 * (1 + int(rng.paretovariate(1.3))))
                self.volume["NIFTY-FUT"] += q
                fut = round((spot + 40) / 0.1) * 0.1
                buy = rng.random() < 0.5 + 0.35 * math.tanh(self.lean)
                bid, ask = round(fut - 0.5, 2), round(fut + 0.5, 2)
                px = ask if buy else bid
                money["NIFTY-FUT"] += q * px
                batch.append(Tick("NIFTY-FUT", t, px, self.volume["NIFTY-FUT"], q, bid, ask, recv_ts=t, vwap=money["NIFTY-FUT"] / self.volume["NIFTY-FUT"]))
                yield batch
            d = next_trading_day(d)
            self.day = d
