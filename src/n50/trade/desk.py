"""Turns ideas into trades and looks after them. The same code runs paper, live and backtest.

Levels are watched on the underlying. Options are what is bought. When history only gives a
candle, and not the order of events inside it, the worse order is assumed.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from ..config import Settings
from ..context.options import YEAR, Contract, black_scholes, pick_option
from ..market.clock import hours_for, ist_date, next_trading_day, to_ist
from ..market.model import Side
from ..risk.costs import OPTIONS, round_trip
from ..signals.idea import Idea
from ..signals.live import OWN_RULES
from .pricing import OptionSource, nearest
from .value import Value, best_contract, endings


@dataclass(slots=True)
class Position:
    id: int
    idea: Idea
    contract: Contract
    lots: int
    qty: int
    premium_in: float
    entry_spot: float
    entry_ts: float
    planned_loss: float
    exit_by: float
    best: float = 0.0    # furthest move in favour, in multiples of risk
    worst: float = 0.0
    exit_reason: str | None = None
    order: dict = field(default_factory=dict)
    plan: dict = field(default_factory=dict)   # what the trade was worth when it was opened


@dataclass(slots=True)
class Trade:
    id: int
    symbol: str
    strategy: str
    side: str
    contract: str
    lots: int
    qty: int
    entry_ts: float
    exit_ts: float
    entry_spot: float
    exit_spot: float
    stop: float
    target: float
    premium_in: float
    premium_out: float
    costs: float
    net: float
    r: float             # result on the underlying in multiples of risk
    reason: str
    best: float
    worst: float
    day: str
    paper_only: bool
    why: str
    trial: bool = False

    @property
    def win(self) -> bool:
        return self.net > 0


def _clock(ts: float) -> str:
    return to_ist(ts).strftime("%H:%M")


class Desk:
    def __init__(self, cfg: Settings, options: OptionSource, *,
                 breadth=None, news=None, final_check: Callable[[str, Side], bool] | None = None,
                 on_event: Callable[[str, dict], None] | None = None, broker=None, record=None,
                 live_check: Callable[[Idea], tuple[bool, str]] | None = None,
                 forecast: Callable[[str, float, float], float | None] | None = None,
                 on_trial: Callable[[str], bool] = lambda strategy: False):
        """forecast(symbol, now, until) is one standard deviation of the coming move, as a share of the price.
        on_trial(strategy) says whether a setup is still being tried out and may trade one lot without a proven edge."""
        self.cfg, self.options = cfg, options
        self.breadth, self.news, self.final_check = breadth, news, final_check
        self.emit = on_event or (lambda kind, data: None)
        self.broker = broker          # None means paper
        self.live_check = live_check  # live volume and odds; absent in backtests
        self.forecast, self.on_trial = forecast, on_trial
        self.record = record          # paper results per strategy; real money needs them to be positive
        self.cash = cfg.risk.capital
        self.waiting: list[Idea] = []
        self.open: list[Position] = []
        self.trades: list[Trade] = []
        self.halted: str | None = None
        self._ids = itertools.count(1)
        self._day: date | None = None
        self._day_net = 0.0
        self._day_losses = 0
        self._day_trial = 0.0         # result today of setups on trial
        self.skipped: dict[str, int] = {}
        self.last: dict[str, float] = {}

    # -- ideas ------------------------------------------------------------------
    def submit(self, idea: Idea, now: float) -> None:
        self._roll(now)
        floor = self.cfg.risk.min_stop_atr * idea.atr
        if idea.atr and idea.risk < floor and idea.strategy != "mtf":
            k = idea.ratio
            idea.stop = idea.entry - idea.side * floor
            idea.target = idea.entry + idea.side * k * floor
        elif idea.atr and idea.risk < floor:
            idea.stop = idea.entry - idea.side * floor  # target belongs to the 1-hour setup and stays
        self.emit("idea", self._idea(idea))
        if idea.ratio + 1e-9 < {"scalp": 1.5, "step_scalp": 1.2, "pullback": 1.2}.get(idea.strategy, self.cfg.min_ratio):
            return self._skip(idea, f"reward-to-risk {idea.ratio:.2f} is too low once the stop has room", now)
        self.waiting = [w for w in self.waiting if not (w.symbol == idea.symbol and w.strategy == idea.strategy)]
        self.waiting.append(idea)

    def rank(self, i: Idea) -> float:
        """Which setup to take when several appear together."""
        score = {"swing": 90.0, "day_trend": 80.0, "step_scalp": 70.0, "pullback": 65.0, "momentum": 60.0, "order_flow": 40.0, "mtf": 30.0, "stock_block": 25.0}.get(i.strategy, 0.0) + 20.0 * (i.symbol == "NIFTY") + i.ratio
        if self.breadth is not None and i.symbol != "NIFTY":
            score += i.side * (self.breadth.conviction(i.symbol) - 50)
        return score

    def _skip(self, idea: Idea, why: str, now: float) -> None:
        key = why.split(":")[0]
        self.skipped[key] = self.skipped.get(key, 0) + 1
        self.emit("skip", {**self._idea(idea), "why": why, "ts": now})

    @staticmethod
    def _idea(i: Idea) -> dict:
        return dict(symbol=i.symbol, side=i.side.name, strategy=i.strategy, entry=round(i.entry, 2),
                    stop=round(i.stop, 2), target=round(i.target, 2), ratio=round(i.ratio, 2),
                    created=i.created, reasons=list(i.reasons))

    # -- prices ------------------------------------------------------------------
    def on_tick(self, symbol: str, price: float, ts: float) -> None:
        self._step(symbol, price, price, price, price, ts, ts, False)

    def on_minute(self, symbol: str, o: float, h: float, l: float, c: float, start: float, end: float) -> None:
        self._step(symbol, o, h, l, c, start, end, True)

    def on_clock(self, now: float) -> None:
        """Time exits must work even when the underlying has stopped printing prices."""
        for p in list(self.open):
            if now >= p.exit_by and p.idea.symbol in self.last:
                self._close(p, self.last[p.idea.symbol], now, "time is up")

    def _step(self, sym, o, h, l, c, t0, t1, bar: bool) -> None:
        self._roll(t0)
        self.last[sym] = c
        for p in [p for p in self.open if p.idea.symbol == sym]:
            self._manage(p, o, h, l, c, t0, t1, bar, entered_now=False)
        if not any(w.symbol == sym for w in self.waiting):
            return
        keep = []
        for w in self.waiting:
            if w.symbol != sym:
                keep.append(w)
                continue
            state = self._try_enter(w, o, h, l, c, t0, t1, bar)
            if state == "wait":
                keep.append(w)
        self.waiting = keep

    def _try_enter(self, w: Idea, o, h, l, c, t0, t1, bar) -> str:
        s = w.side
        if t0 >= w.expires:
            self._skip(w, "expired: price did not reach the entry in time", t0)
            return "done"
        if s * (o - w.stop) <= 0:
            self._skip(w, "cancelled: price reached the stop first", t0)
            return "done"
        if s * (o - w.target) >= 0:
            self._skip(w, "cancelled: price reached the target first", t0)
            return "done"
        if w.needs_touch:
            far = l if s > 0 else h
            if s * (far - w.entry) > 0:
                if s * ((h if s > 0 else l) - w.target) >= 0:
                    self._skip(w, "cancelled: price reached the target first", t0)
                    return "done"
                return "wait"
            if self.final_check and not self.final_check(w.symbol, s):
                if s * (far - w.stop) <= 0:
                    self._skip(w, "cancelled: price reached the stop first", t0)
                    return "done"
                return "wait"
            spot = min(w.entry, o) if s > 0 else max(w.entry, o)
        else:
            spot = o
            # Chasing: the open has already run a quarter of the risk past the planned entry.
            if s * (o - w.entry) > 0.25 * w.risk:
                self._skip(w, "missed: price moved away before the order", t0)
                return "done"
            if any(x is not w and not x.needs_touch and x.created == w.created and t0 < x.expires and self.rank(x) > self.rank(w)
                   for x in self.waiting) and t0 - w.created < 60:
                return "wait"
        why = self._blocked(w, t0)
        if why:
            self._skip(w, why, t0)
            return "done"
        p = self._enter(w, spot, t0)
        if p is not None and bar:
            self._manage(p, spot, h, l, c, t0, t1, bar, entered_now=True)
        return "done"

    # -- entry -------------------------------------------------------------------
    def _blocked(self, w: Idea, now: float) -> str | None:
        r = self.cfg.risk
        if self.halted:
            return f"halted: {self.halted}"
        if w.paper_only and self.broker is not None:
            return "paper only: this strategy cannot use real money"
        if not w.paper_only:
            if _clock(now) >= r.last_entry:
                return "too late in the day"
            if w.strategy not in ("mtf", *OWN_RULES) and r.quiet_from <= _clock(now) < r.quiet_to:
                return "low-volume hour"
            if self.broker is not None and self.record is not None:
                v = self.record.value(w.strategy)
                if v is None or v <= 0:
                    return "this strategy has not made money on paper yet"
            if self._day_net <= -r.max_day_loss_share * r.capital:
                return "daily loss limit reached"
            if self._day_losses >= r.max_losing_trades:
                return "three losing trades today"
        beside = w.strategy == "pullback" and len(self.open) == 1 and self.open[0].idea.strategy == "swing"      # the small trade may stand beside the main one
        if len(self.open) >= r.max_open and not beside:
            return "another trade is open"
        if self.live_check is not None and not w.paper_only:
            ok, why = self.live_check(w)
            if not ok:
                return why
        if self.breadth is not None and w.strategy not in OWN_RULES:
            ok, why = self.breadth.allows(w.side) if w.symbol == "NIFTY" else self.breadth.allows_stock(w.symbol, w.side)
            if not ok:
                return f"{'50 stocks disagree' if w.symbol == 'NIFTY' else 'stock and market disagree'}: {why}"
        return None

    def loss_at_stop(self, c: Contract, spot: float, stop: float, premium: float, now: float) -> float:
        """Rupees lost on one lot if the underlying goes straight to the stop."""
        t = max((c.expiry - now) / YEAR, 1e-6)
        iv = c.iv or 0.15
        a = black_scholes(spot, c.strike, t, 0.06, iv, c.call).price
        b = black_scholes(stop, c.strike, t, 0.06, iv, c.call).price
        out = max(0.05, premium - max(0.0, a - b) - 2 * self.cfg.risk.slippage_points)
        return (premium - out) * c.lot + round_trip(premium, out, c.lot, OPTIONS)

    def _enter(self, w: Idea, spot: float, now: float) -> Position | None:
        r = self.cfg.risk
        size, why = (self.news.check(w.symbol, w.side, now) if self.news else (1.0, ""))
        if size == 0:
            self._skip(w, f"news: {why}", now)
            return None
        outlay = min(self.cash, r.capital * r.max_outlay_share, w.tags.get("max_outlay", 1e18))
        chain = self.options.chain(w.symbol, spot, now)
        allowed = r.capital * r.max_risk_share * size * w.tags.get("share", 1.0)
        if w.tags.get("overnight"):                    # an option that ends today could not be held
            chain = [c for c in chain if ist_date(c.expiry) > ist_date(now)] or chain
        if not w.paper_only:  # a trade may not risk more than what is left of the day's limit
            allowed = min(allowed, r.capital * r.max_day_loss_share + self._day_net)
        exit_by = self._exit_by(w, now)
        cheap = w.tags.get("cheap", False)
        v: Value | None = None
        trial = False
        sd = None if cheap or self.forecast is None else self.forecast(w.symbol, now, exit_by)
        if sd:
            v, trial, why = self._value(w, chain, spot, sd * spot, now, exit_by, outlay, allowed)
            if v is None:
                self._skip(w, why, now)
                return None
            c, loss = v.contract, v.loss
        else:
            c, why = pick_option(nearest(chain), spot, w.side > 0, outlay, now, cheap=cheap)
            if c is None:
                self._skip(w, f"no suitable option: {why}", now)
                return None
        bid, ask = self.options.quote(c, spot, now)
        premium = ask + (0.05 if cheap else r.slippage_points)
        if v is None:
            loss = self.loss_at_stop(c, spot, w.stop, premium, now)
        lots = int(min(allowed // loss, outlay // (premium * c.lot)))
        if lots < 1:
            self._skip(w, f"one lot is too big: it risks ₹{loss:,.0f} and the limit is ₹{allowed:,.0f}", now)
            return None
        if v is not None:
            lots = 1 if trial else max(1, v.best_lots(self.cash, lots))
        need = w.tags.get("min_reward_over_cost")
        if need:
            cost_points = round_trip(premium, premium, c.lot, OPTIONS) / c.lot + 2 * r.slippage_points + (ask - bid)
            if abs(c.delta or 0.5) * w.reward < need * cost_points:
                self._skip(w, "target is too small for its costs", now)
                return None
        plan = {} if v is None else dict(trial=trial, average=round(v.average * lots), win=v.win, target=v.target, worst=round(v.worst * lots), iv=v.iv,
                                         capital_needed=None if trial else v.capital_needed())
        p = Position(next(self._ids), w, c, lots, lots * c.lot, premium, spot, now, loss * lots, exit_by, plan=plan)
        if self.broker is not None:
            placed = self.broker.enter(p)
            if not placed:
                self._skip(w, "broker did not fill the order", now)
                return None
        self.cash -= premium * p.qty
        self.open.append(p)
        self.emit("open", self.describe(p, spot, now))
        return p

    def _exit_by(self, w: Idea, now: float) -> float:
        t = w.tags.get("exit_at") or min(self._at(now, self.cfg.risk.flat_by), hours_for(ist_date(now)).cash_close - 300)
        return min(t, now + w.tags.get("hold", 30 * 60 if w.strategy == "scalp" else 1e9))

    def _value(self, w: Idea, chain: list[Contract], spot: float, sd: float, now: float, exit_by: float, outlay: float,
               allowed: float) -> tuple[Value | None, bool, str]:
        """The best contract for this trade, whether it is only a trial, or the reason not to trade."""
        r = self.cfg.risk
        e = endings(now, exit_by, spot, w.side * (spot - w.stop), w.side * (w.target - spot), sd, w.tags.get("push", 0.0), w.tags.get("lasts", 1e9))
        limits = dict(max_outlay=outlay, slippage=r.slippage_points)
        v, why = best_contract(chain, spot, int(w.side), e, now, max_loss=allowed, **limits)
        if v is not None and v.average > 0:
            if self.broker is not None and v.growth(self.cash) <= 0:
                return None, False, f"this account is too small for one lot: it needs about ₹{v.capital_needed():,.0f}"
            return v, False, "ok"
        reason = f"no suitable option: {why}" if v is None else f"not worth it: the average result is ₹{v.average:,.0f} a lot after charges"
        if self.broker is not None or not self.on_trial(w.strategy):
            return None, False, reason
        left = r.capital * r.trial_day_share + min(0.0, self._day_trial)
        v, why = best_contract(chain, spot, int(w.side), e, now, max_loss=min(allowed, left), near=0.004, **limits)
        return (v, True, "trial") if v is not None else (None, False, f"trial trades have used their limit for today: {why}")

    def _at(self, now: float, hhmm: str) -> float:
        d = to_ist(now)
        h, m = map(int, hhmm.split(":"))
        return d.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()

    def restore(self, trades: list[Trade], positions: list[Position], now: float) -> None:
        """Pick up where the journal left off, so a restart cannot reset the daily limits."""
        self.trades = list(trades)
        self.cash = self.cfg.risk.capital + sum(t.net for t in trades)
        self._roll(now)
        today = [t for t in trades if t.day == self._day.isoformat() and not t.paper_only]
        self._day_net, self._day_losses = sum(t.net for t in today), sum(t.net < 0 for t in today)
        self._day_trial = sum(t.net for t in today if t.trial)
        self.open = list(positions)
        self.cash -= sum(p.premium_in * p.qty for p in positions)
        self._ids = itertools.count(1 + max([t.id for t in trades] + [p.id for p in positions], default=0))

    # -- exits ---------------------------------------------------------------------
    def _manage(self, p: Position, o, h, l, c, t0, t1, bar, entered_now) -> None:
        i, s = p.idea, p.idea.side
        risk = abs(p.entry_spot - i.stop) or 1e-9
        good, bad = (h, l) if s > 0 else (l, h)
        p.best = max(p.best, s * (good - p.entry_spot) / risk)
        p.worst = min(p.worst, s * (bad - p.entry_spot) / risk)
        if not entered_now and t0 >= p.exit_by:
            return self._close(p, o, t0, "time is up")
        if s * (bad - i.stop) <= 0:                           # the stop is always checked first
            fill = min(i.stop, o) if s > 0 else max(i.stop, o)  # a gap fills at the first price, not the stop
            return self._close(p, fill, t0, "stop-loss")
        if entered_now and i.needs_touch:
            return  # the target may have traded before our entry inside this candle, so it does not count
        if s * (good - i.target) >= 0:
            return self._close(p, i.target, t0, "target")
        if p.exit_reason:
            return self._close(p, c, t1, p.exit_reason)

    def hold(self, p: Position, now: float) -> float:
        """You said yes: the trade may stay until 3:20 PM of the next trading day."""
        d = next_trading_day(ist_date(now))
        p.exit_by = self._at(hours_for(d).open, self.cfg.risk.flat_by)
        p.plan["nights"] = p.plan.get("nights", 0) + 1
        return p.exit_by

    def request_exit(self, symbol: str, side: Side, reason: str, strategy: str | None = None) -> None:
        """Called on a closed candle that breaks the trade's structure. Exits at the next price."""
        for p in self.open:
            if p.idea.symbol == symbol and p.idea.side is side and (strategy is None or p.idea.strategy == strategy):
                p.exit_reason = p.exit_reason or reason

    def close_all(self, prices: dict[str, float], now: float, reason: str) -> None:
        self.waiting.clear()
        for p in list(self.open):
            self._close(p, prices.get(p.idea.symbol, p.entry_spot), now, reason)

    def _close(self, p: Position, spot: float, now: float, reason: str) -> None:
        bid, _ = self.options.quote(p.contract, spot, now)
        out = max(0.05, bid - (0.05 if p.idea.tags.get("cheap") else self.cfg.risk.slippage_points))
        if self.broker is not None:
            out = self.broker.exit(p, reason) or out
        costs = round_trip(p.premium_in, out, p.qty, OPTIONS)
        net = (out - p.premium_in) * p.qty - costs
        self.cash += out * p.qty - costs
        self.open.remove(p)
        i = p.idea
        risk = abs(p.entry_spot - i.stop) or 1e-9
        t = Trade(p.id, i.symbol, i.strategy, i.side.name, p.contract.symbol, p.lots, p.qty, p.entry_ts, now,
                  p.entry_spot, spot, i.stop, i.target, p.premium_in, out, costs, net,
                  i.side * (spot - p.entry_spot) / risk, reason, p.best, p.worst,
                  ist_date(now).isoformat(), i.paper_only, "; ".join(i.reasons), bool(p.plan.get("trial")))
        self.trades.append(t)
        if not i.paper_only:
            self._day_net += net
            self._day_losses += net < 0
            self._day_trial += net if p.plan.get("trial") else 0.0
        self.emit("close", {f: getattr(t, f) for f in Trade.__slots__})

    def _roll(self, now: float) -> None:
        d = ist_date(now)
        if d != self._day:
            self._day, self._day_net, self._day_losses, self._day_trial = d, 0.0, 0, 0.0
            self.waiting.clear()

    def describe(self, p: Position, spot: float, now: float) -> dict:
        bid, _ = self.options.quote(p.contract, spot, now)
        open_net = (bid - p.premium_in) * p.qty - round_trip(p.premium_in, bid, p.qty, OPTIONS)
        return dict(id=p.id, **self._idea(p.idea), contract=p.contract.symbol, lots=p.lots, qty=p.qty,
                    premium_in=round(p.premium_in, 2), premium_now=round(bid, 2), entry_spot=round(p.entry_spot, 2),
                    spot=round(spot, 2), entry_ts=p.entry_ts, planned_loss=round(p.planned_loss), net=round(open_net),
                    exit_by=p.exit_by, paper_only=p.idea.paper_only, plan=p.plan)
