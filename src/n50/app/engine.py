"""One worker thread owns all trading state. Feeds, news and the web page only post messages to it."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import asdict, replace
from datetime import date
from typing import Callable

from ..config import Settings
from ..context.breadth import BreadthEngine
from ..context.flow import Footprint
from ..context.news import NewsEngine
from ..context.odds import LiveOdds, gather
from ..context.options import ChainView, read_chain
from ..context.tape import FlowBoard, Tape
from ..context.volatility import VolForecast
from ..market.clock import hours_for, in_session, is_trading_day, ist_date, next_trading_day, to_ist
from ..market.model import TIMEFRAMES, ClosedCandle, Side, Tick
from ..market.universe import members
from ..research.ordertest import OrderTest
from ..research.scoreboard import Scoreboard, typical_cost
from ..research.scoring import SignalScorer
from ..risk.gate import evaluate
from ..risk.probability import TrackRecord, path_odds, wilson
from ..signals.idea import Idea
from ..signals.live import LIVE, OWN_RULES, DayTrend, Momentum, OrderFlow, StockBlock
from ..signals.pace import Pace, pace
from ..signals.steps import NAMES as STEPS, Now, Steps, view
from ..signals.pipeline import SymbolPipeline
from ..store import Journal
from ..trade.desk import Desk, Position
from ..trade.pricing import OptionSource
from ..trade.runner import Runner
from ..trade.value import market_vol, push_from

log = logging.getLogger("n50.engine")
FUT = "NIFTY-FUT"
STALE = 15.0


class Engine:
    def __init__(self, cfg: Settings, options: OptionSource, journal: Journal, *, day, label: str,
                 flow_quality: str = "estimate", news: NewsEngine | None = None, broker=None, clock: Callable[[], float] = time.time,
                 memory=None):
        """memory is the folder that keeps what the live tests have learned between days."""
        self.cfg, self.options, self.journal, self.label = cfg, options, journal, label
        self.now = clock
        self.mode = "live" if broker else ("demo" if label.startswith("Demo") else "paper")
        self.members = members(day)
        self.breadth = BreadthEngine(self.members, cfg.breadth_need)
        self.news = news or NewsEngine(self.members)
        self.flow = Footprint(quality=flow_quality)
        self.desk = Desk(cfg, options, breadth=self.breadth, news=self.news, broker=broker,
                         final_check=lambda s, side: self.runners[s].pipe.confirm.final_check(side), on_event=self._event,
                         live_check=self._live_check, forecast=self._forecast,
                         on_trial=lambda s: s in LIVE and self.scores.count(s) < cfg.bench_after)
        self.board = FlowBoard(self.members)
        self.fut = Tape(FUT)
        self.odds = LiveOdds(memory / "live-odds.json" if memory else None)
        self.order_test = OrderTest(memory / "order-test.json" if memory else None)
        self.vols = {s: VolForecast() for s in ["NIFTY"] + [m.symbol for m in self.members]}
        self.implied: float | None = None
        self.scores = Scoreboard(cfg.bench_after, proven=("day_trend",))
        self.scores.on_result = lambda s, day, r: journal.score(self.mode, s, day, r)
        self.day_trend, self.momentum, self.order_flow, self.stock_block = DayTrend(), Momentum(), OrderFlow(), StockBlock()
        self.steps = Steps()
        self.hold_ask: dict | None = None        # the question whether a trade may stay overnight
        self._hold_said: set[tuple[int, str]] = set()
        self._bars: dict[int, list[float]] = {}   # NIFTY futures volume per minute: [bought, sold]
        self.live_since: float | None = None
        self.runners: dict[str, Runner] = {}
        for s in ["NIFTY"] + [m.symbol for m in self.members]:
            on = cfg.strategies if s == "NIFTY" else tuple(x for x in cfg.strategies if x not in ("scalp", "closing_auction"))
            if s != "NIFTY" and not cfg.trade_stocks:
                on = ()
            self.runners[s] = Runner(SymbolPipeline(s, "CASH", on, cfg.min_ratio, self.flow if s == "NIFTY" else None, cfg.rewards), self.desk)
        self.scorer = SignalScorer()
        self.record = TrackRecord()
        self.chain_view: ChainView | None = None
        self.future: float | None = None
        self.vix: float | None = None
        self._fut_base: tuple[float, float] | None = None
        self._last_tick: dict[str, float] = {}
        self.events: deque[dict] = deque(maxlen=80)
        self.status: dict[str, str] = {}
        self.manual_halt = False
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self.view: dict = {"loading": True, "label": label}
        self.approval: dict | None = None
        self._approval_answer = threading.Event()
        self._approved = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t_view = 0.0
        self._t_clock = 0.0

    # -- called from other threads -------------------------------------------------
    def post(self, t: Tick) -> None:
        self._q.put(t)

    def ask(self, fn: Callable[[], object], timeout: float = 5.0):
        """Run fn on the worker thread and return its result."""
        f: Future = Future()
        self._q.put((fn, f))
        return f.result(timeout)

    def tell(self, fn: Callable[[], object]) -> None:
        self._q.put((fn, None))

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._q.put(None)
        if self._thread:
            self._thread.join(5)

    def answer(self, position_id: int, yes: bool) -> bool:
        a = self.approval
        if not a or a["id"] != position_id:
            return False
        self._approved = yes
        self._approval_answer.set()
        return True

    # -- overnight --------------------------------------------------------------------
    def _ask_to_hold(self, now: float) -> None:
        """From 3:00 to 3:20 PM: a swing trade that is ahead, with its trend intact and its target not reached, may stay only if you say yes.
        Without an answer it is closed. The stop cannot protect against a gap at the open, so the news is shown beside the question."""
        self.hold_ask = None
        d, flat = ist_date(now), self.desk._at(now, self.cfg.risk.flat_by)
        if not flat - 1200 <= now < flat or self.desk.broker is not None:
            return
        n = self.runners["NIFTY"].pipe
        for p in self.desk.open:
            i, spot = p.idea, self.desk.last.get(p.idea.symbol, p.entry_spot)
            ahead = i.side * (spot - p.entry_spot) / (i.risk or 1.0)
            way = "up" if i.side > 0 else "down"
            trends = {k: n.engines[k].trend(spot) for k in ("15m", "1h", "4h")}
            if i.strategy != "swing" or p.exit_by > flat or (p.id, str(d)) in self._hold_said or ist_date(p.contract.expiry) <= d or ahead < 0.5 or trends["1h"] != way or trends["15m"] not in (way, "sideways"):
                continue
            until = next_trading_day(d)
            news = [x for x in self.news.items.values() if now - x.seen < 86400 and (not x.symbols or "NIFTY" in x.symbols)]
            self.hold_ask = {**self.desk.describe(p, spot, now), "until": flat, "to_go": round(i.side * (i.target - spot)), "ahead": round(ahead, 1), "trends": trends,
                             "next_day": until.strftime("%A %d %B"), "expiry": ist_date(p.contract.expiry).strftime("%d %B"),
                             "bad_news": [x.title for x in sorted(news, key=lambda x: i.side * x.score)[:2] if i.side * x.score < -0.2]}
            return

    def answer_hold(self, position_id: int, yes: bool) -> bool:
        now = self.now()
        p = next((x for x in self.desk.open if x.id == position_id), None)
        if p is None or self.hold_ask is None or self.hold_ask["id"] != position_id:
            return False
        self._hold_said.add((p.id, str(ist_date(now))))
        self.hold_ask = None
        if yes:
            self.desk.hold(p, now)
            self.journal.save_open(self.mode, self.desk.open)
        self._event("hold", {**self.desk._idea(p.idea), "contract": p.contract.symbol, "why": f"held overnight until {to_ist(p.exit_by):%d %b, %H:%M}, as you said" if yes else "not held overnight, as you said"})
        return True

    def approve(self, p: Position, wait: float = 20.0) -> bool:
        """Blocks the worker, which is safe because live mode holds one position at a time."""
        self._approval_answer.clear()
        self._approved = False
        self.approval = {**self.desk.describe(p, p.entry_spot, p.entry_ts), "until": time.time() + wait}
        try:
            return self._approval_answer.wait(wait) and self._approved
        finally:
            self.approval = None

    # -- start-up ----------------------------------------------------------------------
    def warm(self, history: dict[str, list[ClosedCandle]], progress: Callable[[str], None] = lambda s: None) -> None:
        """Feeds history to the signals without trading on it."""
        for n, (s, r) in enumerate(self.runners.items()):
            progress(f"reading history {n + 1} of {len(self.runners)}")
            for c in history.get(s, []):
                r.pipe.minute(c)
                self.vols[s].minute(c)
                if s == "NIFTY":
                    self.scorer.on_minute(c, r.pipe.signals())
            self.board.learn_usual(s, [c for c in history.get(s, []) if ist_date(c.start) < ist_date(self.now() or c.end + 86400)])
            r._seen = r.pipe.engines["5m"].candles[-1].end if r.pipe.engines["5m"].candles else 0
            self._sync(s)
        self.order_test.learn_beta(history)

    def restore(self, now: float) -> None:
        trades = self.journal.trades(self.mode)
        self.desk.restore(trades, self.journal.load_open(self.mode), now)
        for t in trades:
            self.record.add(t.strategy, t.win, t.net)
            if t.strategy == "day_trend":
                self.day_trend.traded = date.fromisoformat(t.day)
            if t.strategy == "momentum":
                self.momentum.done.add((date.fromisoformat(t.day), "fast" if "left the range" in t.reasons else "moving"))
        for p in self.desk.open:
            if p.idea.strategy == "day_trend":
                self.day_trend.traded = ist_date(p.entry_ts)
            if p.idea.strategy == "momentum":
                self.momentum.done.add((ist_date(p.entry_ts), "fast" if "left the range" in p.idea.reasons[0] else "moving"))
        for strategy, day, r in self.journal.scores("paper" if self.mode == "live" else self.mode):
            self.scores.record(strategy, day, r, tell=False)

    # -- worker ------------------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                m = self._q.get(timeout=0.25)
            except queue.Empty:
                m = ()
            try:
                if isinstance(m, Tick):
                    self._tick(m)
                elif m:
                    fn, f = m
                    try:
                        r = fn()
                        if f:
                            f.set_result(r)
                    except Exception as e:
                        if f:
                            f.set_exception(e)
                        else:
                            raise
                now = self.now()
                if now - self._t_clock >= 1.0 or now < self._t_clock:
                    self._t_clock = now
                    self._clock(now)
                if time.monotonic() - self._t_view >= 0.5:
                    self.view = self._build(now)
                    self._t_view = time.monotonic()
            except Exception as e:
                # An error in one message must not stop exits from being managed, but it does stop new trades.
                log.exception("engine error")
                self.desk.halted = f"internal error: {type(e).__name__}"
                self._event("error", {"why": f"{type(e).__name__}: {e}"})

    def _tick(self, t: Tick) -> None:
        self._last_tick[t.symbol] = self.now()
        if t.symbol == FUT:
            self.future = t.price
            self.flow.update(t.ts, t.price, t.volume_total, t.qty, t.bid, t.ask)
            b0, s0 = self.fut.bought, self.fut.sold
            self.fut.update(t)
            bar = self._bars.setdefault(int(t.ts // 60 * 60), [0.0, 0.0])
            bar[0] += max(0.0, self.fut.bought - b0)
            bar[1] += max(0.0, self.fut.sold - s0)
            if len(self._bars) > 3000:
                del self._bars[next(iter(self._bars))]
            # Between 3:30 and 3:45 PM only futures move, so they carry the index price forward.
            if self._fut_base is None:
                h = hours_for(ist_date(t.ts))
                if h.cash_close <= t.ts < h.fno_close and "NIFTY" in self.desk.last:
                    self._fut_base = (self.desk.last["NIFTY"], t.price)
            if self._fut_base:
                self.desk.on_tick("NIFTY", self._fut_base[0] + t.price - self._fut_base[1], t.ts)
            return
        self._fut_base = None
        r = self.runners.get(t.symbol)
        if r is None:
            return
        ones = r.pipe.engines["1m"].candles
        before = ones[-1].end if ones else 0
        self.scores.price(t.symbol, t.price, t.ts)
        for i in r.tick(t):
            self.scores.add(i)
        if t.symbol == "NIFTY":
            self.board.nifty = t.price
            self.board.nifty_prev = t.prev_close or r.pipe.levels.prev_close or self.board.nifty_prev
            self.live_since = self.live_since or t.ts
            self.odds.follow(t.ts, t.price, r.pipe.engines["5m"].atr if in_session(t.ts) else None)
        elif t.symbol in self.board.tapes:
            tape = self.board.tapes[t.symbol]
            tape.update(t)
            if tape.prev_close is None:
                tape.prev_close = r.pipe.levels.prev_close
        st = self.breadth.stocks.get(t.symbol)
        if st is not None:
            st.last = t.price
        if ones and ones[-1].end != before:
            self._minute(t.symbol, ones[-1])

    def _minute(self, s: str, c: ClosedCandle) -> None:
        self._sync(s)
        self.vols[s].minute(c)
        if s == "NIFTY":
            self.scorer.on_minute(c, self.runners[s].pipe.signals())

    def _sync(self, s: str) -> None:
        st = self.breadth.stocks.get(s)
        lv = self.runners[s].pipe.levels
        if st is None or not lv.minutes:
            return
        st.open, st.prev_close, st.vwap = lv.minutes[0].open, lv.prev_close, lv.vwap
        st.last = st.last or lv.minutes[-1].close
        sig = self.runners[s].pipe.engines["15m"].signal
        st.trend = sig.trend if sig else "sideways"

    def set_oi(self, symbol: str, oi: float | None, prev: float | None) -> None:
        st = self.breadth.stocks.get(symbol)
        if st is not None and oi:
            st.oi, st.oi_open = oi, prev or st.oi_open or oi

    def set_high(self, symbol: str, high: float) -> None:
        self.breadth.stocks[symbol].high52 = high

    def set_chain(self, chain, spot: float, now: float) -> None:
        self.chain_view = read_chain(chain, spot, now)
        self.implied = market_vol(chain, spot, now)

    def _clock(self, now: float) -> None:
        for s, r in self.runners.items():
            ones = r.pipe.engines["1m"].candles
            before = ones[-1].end if ones else 0
            for i in r.clock(now):
                self.scores.add(i)
            if ones and ones[-1].end != before:
                self._minute(s, ones[-1])
        self._live(now)
        self._ask_to_hold(now)
        self.desk.on_clock(now)
        why = None
        broken = getattr(self.desk.broker, "broken", None)
        if broken:
            why = broken
        elif self.manual_halt:
            why = "stopped by you"
        elif in_session(now) and now - self._last_tick.get("NIFTY", 0) > STALE:
            why = "no fresh NIFTY prices"
        if self.desk.halted and self.desk.halted.startswith("internal error"):
            return
        self.desk.halted = why

    # -- live volume ------------------------------------------------------------------------
    def _live(self, now: float) -> None:
        """Once a second: read where orders are going, update the odds, look for live setups and fading trades."""
        n = self.runners["NIFTY"].pipe
        if not in_session(now) or self.board.nifty is None or now - self._last_tick.get("NIFTY", 0) > STALE:
            self.odds.drop()
            self.order_test.drop()
            return
        self.board.refresh(now)
        atrs = {s: self.runners[s].pipe.engines["5m"].atr for s in self.board.tapes}
        self.order_test.look(now, self.board.nifty, self.board.rows, atrs)
        atr, up_down = n.engines["5m"].atr, self.board.index_leaning()
        trend = tuple(e.signal.trend if (e := n.engines[k]).signal else None for k in ("5m", "15m", "1h"))
        self.odds.read(gather(move5=self.board.nifty_move(now), atr5=atr, price=self.fut.price, vwap=self.fut.vwap, busy=self.board.index_busy(),
                              stock_push=self.board.index_push(), fut_lean=self.fut.lean_now(now, 5), fut_busy=self.fut.busy(now, 5),
                              waiting=self.board.index_waiting(), up_share=up_down[0], down_share=up_down[1], trends=trend))
        for p in self.desk.open:
            i = p.idea
            if now - p.entry_ts < 120:
                continue
            if i.strategy == "swing" and all(n.engines[k].trend(self.board.nifty) == ("down" if i.side > 0 else "up") for k in ("15m", "1h")):
                self.desk.request_exit("NIFTY", i.side, "the 15m and 1h trend turned", "swing")
            elif i.strategy == "order_flow" and self.order_flow.faded(i.side, self.odds):
                self.desk.request_exit("NIFTY", i.side, "the orders turned round", "order_flow")
            elif i.strategy == "stock_block" and self.stock_block.faded(now, i.side, self.board.tapes[i.symbol]):
                self.desk.request_exit(i.symbol, i.side, "momentum faded", "stock_block")
        # The first five minutes are left alone, so that the five-minute readings are complete.
        if now - max(self.live_since or now, hours_for(ist_date(now)).open) < 300:
            return
        new: list[Idea] = []
        e5 = n.engines["5m"]
        over = self.fut.price - self.fut.vwap if self.fut.price and self.fut.vwap else None
        if "day_trend" in self.cfg.strategies and e5.candles:
            live = tuple(n.engines[k].trend(self.board.nifty) for k in ("5m", "15m", "1h"))      # with the price now, not the last close
            i = self.day_trend.look(now, self.board.nifty, atr, over, live, n.levels.minutes)
            new += [i] if i else []
        if "swing" in self.cfg.strategies and hours_for(ist_date(now)).open + 1800 <= now <= hours_for(ist_date(now)).open + 19800:
            new += [i for i in self.steps.look(self._now(now)) if i.strategy in self.cfg.strategies]
        if "momentum" in self.cfg.strategies:
            i = self.momentum.look(now, self.board.nifty, atr, over, self._pace("NIFTY", now), self.odds)
            new += [i] if i else []
        if "order_flow" in self.cfg.strategies:
            i = self.order_flow.look(now, self.board.nifty, atr, self.board, self.odds, e5.swing_low, e5.swing_high)
            new += [i] if i else []
        if "stock_block" in self.cfg.strategies and self.cfg.trade_stocks:
            new += self.stock_block.look(now, self.board, atrs, self.odds.p, self.order_test.push)
        for i in new:
            why = self._wait(i, now)
            if why:                                    # not traded, but followed on the scoreboard, so that waiting can be judged
                self.scores.add(replace(i, strategy=i.strategy + "_waited"))
                self.desk.skipped["wait"] = self.desk.skipped.get("wait", 0) + 1
                self._event("skip", {**self.desk._idea(i), "why": why, "ts": now})
                continue
            if i.tags.get("first", True):
                self.scores.add(i)
            self.desk.submit(i, now)

    def _now(self, now: float) -> Now:
        """NIFTY on every timeframe with the candles still forming, the prices that matter, and where live orders point."""
        p, price = self.runners["NIFTY"].pipe, self.board.nifty
        lv, cv = p.levels, self.chain_view
        marks = [(x, t) for x, t in ((lv.prev_high, "yesterday's high"), (lv.prev_low, "yesterday's low"), (lv.or_high, "the opening range high"), (lv.or_low, "the opening range low"),
                                     (lv.prev_area.high if lv.prev_area else None, "yesterday's value area high"), (lv.prev_area.low if lv.prev_area else None, "yesterday's value area low"),
                                     (cv.call_wall if cv else None, "the largest call strike"), (cv.put_wall if cv else None, "the largest put strike")) if x]
        tf = {k: view(p.engines[k], p.builder.running.get(k), now) for k in ("1m", "5m", "15m", "1h", "4h")}
        return Now(now, price, tf, marks, self._pace("NIFTY", now), self.odds.now["stocks"], self.odds.now["futures"], typical_cost("NIFTY", price))

    def _pace(self, symbol: str, now: float) -> Pace | None:
        p = self.runners[symbol].pipe
        today = p.levels.minutes
        if not today or ist_date(today[-1].start) != ist_date(now) or p.last_price is None:
            return None
        return pace(today, p.last_price, p.engines["5m"].atr)

    def _wait(self, i: Idea, now: float) -> str | None:
        """The reason to wait, if there is one. Setups that go with a move need one. Setups that go back into a range need its edge, and nothing running against them."""
        if i.strategy in STEPS or i.paper_only:
            return None                                # they ask that themselves
        n = self.runners[i.symbol].pipe
        way, against = ("up", "down") if i.side > 0 else ("down", "up")
        big = [n.engines[k].trend(n.last_price) if n.last_price else "sideways" for k in ("1h", "4h")]
        if against in big or (i.strategy in ("day_trend", "momentum", "stock_block") and big[0] != way):
            return f"wait: the base does not agree, 1h {big[0]}, 4h {big[1]}"
        if i.strategy in ("day_trend", "momentum"):
            return None                                # they ask for a moving market themselves
        q = self._pace(i.symbol, now)
        if q is None or q.runs(i.side):
            return None
        back = i.strategy in ("failed_breakout", "scalp", "mtf")
        if back and not q.runs(-i.side) and q.edge(self.runners[i.symbol].pipe.last_price, i.side):
            return None
        return f"wait: {i.symbol} is {q.text.replace(', waiting', '')}, range {q.low:,.0f} to {q.high:,.0f}"

    def _live_check(self, w: Idea) -> tuple[bool, str]:
        """Chart setups trade only when live volume agrees. Every setup must keep earning its place live."""
        bench = self.scores.benched(w.strategy)
        if bench:
            return False, bench
        if self.cfg.account and w.strategy not in self.cfg.account:
            return False, "scored only: trades come through the 1h/4h, 15m and 5m base"
        why = self._wait(w, self.now())
        if why:
            return False, why
        if w.strategy in OWN_RULES:
            return True, ""
        if w.symbol == "NIFTY":
            p = self.odds.p if w.side > 0 else 1 - self.odds.p
            if p < 0.5:
                return False, f"live odds point the other way: {p:.0%} for this side"
            w.tags.update(push=push_from(p, self.runners["NIFTY"].pipe.engines["5m"].atr or w.atr), lasts=3600.0)
            return True, ""
        row = next((r for r in self.board.rows if r.symbol == w.symbol), None)
        if row is None or w.side * row.score < 20:
            return False, "live orders do not agree with this stock trade"
        w.tags.update(push=self.order_test.push(self.runners[w.symbol].pipe.engines["5m"].atr or w.atr), lasts=3600.0)
        return True, ""

    def _forecast(self, symbol: str, now: float, until: float) -> float | None:
        return self.vols[symbol].move(now, until, self.vix if symbol == "NIFTY" else None)

    def _vol_view(self, now: float) -> dict:
        """Is the option price asking for more movement than there is likely to be?"""
        v, d = self.vols["NIFTY"], ist_date(now)
        rest = v.move(now, hours_for(d).cash_close, self.vix) if in_session(now) else None
        return dict(forecast=v.yearly(self.vix), implied=self.implied, rest=rest * self.board.nifty if rest and self.board.nifty else None)

    def _pace_view(self, now: float) -> dict | None:
        q = self._pace("NIFTY", now) if in_session(now) else None
        return dict(text=q.text, side=q.side, low=q.low, high=q.high, straight=q.straight) if q else None

    def _flow_view(self) -> dict:
        b = self.board
        row = lambda r: dict(symbol=r.symbol, name=r.name, sector=r.sector, weight=round(r.weight, 2), price=r.price, change=r.change, push=r.push5,  # noqa: E731
                             push30=r.push30, score=round(r.score), net5=r.net5, net30=r.net30, net_day=r.net_day, delta=r.delta, busy=r.busy, waiting=r.waiting,
                             vwap=r.vwap, points=r.points, points5=r.points5,
                             block=dict(low=r.block.low, high=r.block.high, times=r.block.times, side=r.block.side.name) if r.block else None)
        cards = {}
        for side in Side:
            for r in b.top(side):
                sup = self.runners[r.symbol].pipe.engines["15m"].signal
                st = self.breadth.stocks[r.symbol]
                tape = b.tapes[r.symbol]
                near = sorted(tape.at_price.items(), key=lambda kv: abs(kv[0] - r.price))[:24]
                cards[r.symbol] = dict(build_up=st.build_up, oi=st.oi_change, support=sup.support if sup else None, resistance=sup.resistance if sup else None,
                                       profile=[[p, *v] for p, v in sorted(near, reverse=True)])
        prints = sorted(((p, s) for s, t in b.tapes.items() for p in t.prints), key=lambda x: -x[0].ts)[:12]
        return dict(rows=[row(r) for r in b.rows], cards=cards, top_buy=[r.symbol for r in b.top(Side.LONG)], top_sell=[r.symbol for r in b.top(Side.SHORT)],
                    push5=b.index_push(5), push30=b.index_push(30), busy=b.index_busy(), waiting=b.index_waiting(), leaning=b.index_leaning(),
                    points=sum(r.points for r in b.rows), points5=sum(r.points5 for r in b.rows), covered=b.covered,
                    fut=dict(net=self.fut.delta, lean=self.fut.lean_now(self.now(), 5), busy=self.fut.busy(self.now(), 5), vwap=self.fut.vwap),
                    prints=[dict(symbol=s, ts=p.ts, side=p.side, value=p.value, price=p.price) for p, s in prints])

    def _event(self, kind: str, data: dict) -> None:
        now = self.now()
        why = str(data.get("why", "")).split(":")[0]
        again = data.get("strategy") in ("day_trend", "momentum") and kind in ("idea", "skip") and any(
            e["kind"] == kind and e["strategy"] == data["strategy"] and str(e["why"] or "").split(":")[0] == why and ist_date(e["ts"]) == ist_date(now) for e in self.events)
        if not again and not (kind == "skip" and why.startswith("another trade")):  # counted, but too many to list
            self.events.appendleft({"ts": now, "kind": kind, **{k: data.get(k) for k in ("symbol", "side", "strategy", "why", "reason", "net", "contract")}})
        self.journal.event(kind, data, now)
        if kind == "close":
            self.journal.trade(self.mode, data)
            self.record.add(data["strategy"], data["net"] > 0, data["net"])
        if kind == "open" and data["strategy"] == "day_trend":
            self.day_trend.traded = ist_date(now)
        if kind == "open" and data["strategy"] == "momentum":
            self.momentum.done.add((ist_date(now), "fast" if "left the range" in data["reasons"][0] else "moving"))
        if kind in ("open", "close"):
            self.journal.save_open(self.mode, self.desk.open)

    # -- what the page shows --------------------------------------------------------------
    def gate(self) -> list:
        trades = [dict(net=t.net, day=t.day, paper_only=t.paper_only) for t in self.desk.trades]
        return evaluate(trades, self.cfg.risk.capital, self.cfg.gate, len(self.cfg.strategies))

    def timeframes(self, symbol: str) -> list[dict]:
        p = self.runners[symbol].pipe
        prev = p.previews()
        out = []
        for tf in TIMEFRAMES:
            s = p.engines[tf.label].signal
            v = prev.get(tf.label)
            rate, n = self.scorer.rate(tf.label) if symbol == "NIFTY" else (None, 0)
            out.append(dict(tf=tf.label, trend=s.trend if s else None, status=s.status if s else "none",
                            side=s.side.name if s and s.side else None, entry=s.entry if s else None, stop=s.stop if s else None,
                            target=s.target if s else None, support=s.support if s else None, resistance=s.resistance if s else None,
                            reasons=list(s.reasons) if s else [], asof=s.asof if s else None, rate=rate, n=n,
                            running=None if not v else dict(trend=v.trend, status=v.status, side=v.side.name if v.side else None,
                                                            reasons=list(v.reasons), ends=v.candle_end, close=v.close)))
        return out

    def candles(self, symbol: str, tf: str) -> dict:
        p = self.runners[symbol].pipe
        r = p.builder.running.get(tf)
        lv = p.levels
        # The index has no volume of its own, so its VWAP is the futures VWAP less today's futures premium.
        if symbol == "NIFTY":
            vwap = self.fut.vwap - self.fut.price + self.board.nifty if self.fut.vwap and self.fut.price and self.board.nifty else None
        else:
            vwap = self.board.tapes[symbol].vwap

        def volume(c) -> list[float]:
            """Bought and sold in this candle: NIFTY futures for the index, the stock's own trade otherwise."""
            if symbol == "NIFTY":
                ks = [self._bars[t] for t in range(int(c.start), int(min(c.end, c.start + 23400)), 60) if t in self._bars]
                return [sum(k[0] for k in ks), sum(k[1] for k in ks)]
            ms = [m for m in self.board.tapes[symbol].minutes if c.start <= m.start < c.end]
            return [sum(m.bought for m in ms), sum(m.sold for m in ms)]

        row = lambda c: [c.start, c.open, c.high, c.low, c.close, *volume(c)]  # noqa: E731
        return dict(symbol=symbol, tf=tf, closed=[row(c) for c in list(p.engines[tf].candles)[-90:]], running=row(r) if r else None,
                    levels={k: v for k, v in dict(prev_high=lv.prev_high, prev_low=lv.prev_low, or_high=lv.or_high, or_low=lv.or_low,
                                                  va_high=lv.prev_area.high if lv.prev_area else None,
                                                  va_low=lv.prev_area.low if lv.prev_area else None, vwap=vwap).items() if v is not None},
                    blocks=[[b.made, b.low, b.high, b.side.name] for b in self.board.tapes[symbol].blocks] if symbol in self.board.tapes else [])

    def _odds(self, p: Position, now: float) -> dict | None:
        cs = [c.close for c in self.runners[p.idea.symbol].pipe.engines["1m"].candles]
        if len(cs) < 61:
            return None
        import numpy as np

        spot = self.desk.last.get(p.idea.symbol, p.entry_spot)
        o = path_odds(np.diff(np.log(cs)), spot, int(p.idea.side), p.idea.stop, p.idea.target, int(max(1, (p.exit_by - now) // 60)), 2000)
        return asdict(o) if o else None

    def _build(self, now: float) -> dict:
        d, n = self.desk, self.runners["NIFTY"].pipe
        lv = n.levels
        trades = d.trades
        real = [t for t in trades if not t.paper_only]
        wins = sum(t.win for t in real)
        b = self.breadth.read()
        per = {}
        for t in trades:
            x = per.setdefault(t.strategy, [0, 0, 0.0])
            x[0] += 1
            x[1] += t.win
            x[2] += t.net
        prices = {p.idea.symbol: d.last.get(p.idea.symbol, p.entry_spot) for p in d.open}
        day = ist_date(now)
        return dict(
            loading=False, label=self.label, mode=self.mode, now=now, clock=to_ist(now).strftime("%d %b %Y, %H:%M:%S"),
            session="open" if in_session(now, "FNO") else ("closed" if is_trading_day(day) else "holiday"),
            halted=d.halted, status=dict(self.status), quality=self.flow.quality,
            price=n.last_price, prev_close=lv.prev_close, vwap=lv.vwap if any(c.volume for c in lv.minutes[-5:]) else None, future=self.future, vix=self.vix,
            ladder=n.confirm.stage(), ladder_cancelled=n.confirm.cancelled[-3:],
            breadth=None if b is None else dict(up=b.up, down=b.down, advancers=b.advancers, decliners=b.decliners,
                                                concentration=b.concentration, sectors=b.sectors),
            stocks=[dict(symbol=s.member.symbol, name=s.member.name, sector=s.member.sector, weight=round(s.member.weight, 2), last=s.last,
                         change=s.change, below_high=100 * (s.last / s.high52 - 1) if s.high52 and s.last else None, conviction=round(c), trend=s.trend, vwap=s.vwap, build_up=s.build_up) for s, c in self.breadth.ranked()],
            chain=asdict(self.chain_view) if self.chain_view else None,
            footprint=[dict(start=f.start, delta=f.delta, bought=f.bought, sold=f.sold, high=f.high, low=f.low,
                            cells=sorted(([p, *c] for p, c in f.cells.items()), reverse=True)) for f in list(self.flow.bars)[-6:]],
            big_trades=self.flow.big_trades(6),
            news=[dict(title=i.title, source=i.source, seen=i.seen, symbols=i.symbols, score=round(i.score, 2))
                  for i in sorted(tuple(self.news.items.values()), key=lambda i: -i.seen)[:12]],
            flow=self._flow_view(), chance=dict(p=self.odds.p, table=self.odds.table(), score=self.odds.score(),
                                                testing=self.odds.bet is not None),
            pace=self._pace_view(now), steps=self.steps.now if in_session(now) else None, hold=self.hold_ask, scores=self.scores.table(), vol=self._vol_view(now), ordertest=self.order_test.view(),
            open=[{**d.describe(p, prices[p.idea.symbol], now), "odds": self._odds(p, now)} for p in d.open],
            waiting=[d._idea(w) for w in d.waiting], events=list(self.events)[:30],
            trades=[{k: getattr(t, k) for k in ("id", "symbol", "strategy", "side", "contract", "lots", "entry_ts", "exit_ts", "premium_in",
                                                "premium_out", "net", "costs", "r", "reason", "paper_only")} for t in trades[-40:]][::-1],
            equity=[0.0] + list(_running(t.net for t in trades[-400:])),
            stats=dict(trades=len(real), wins=wins, range=wilson(wins, len(real)), net=sum(t.net for t in trades), costs=sum(t.costs for t in trades),
                       cash=d.cash, capital=self.cfg.risk.capital, per=[dict(name=k, n=v[0], wins=v[1], net=v[2]) for k, v in sorted(per.items())]),
            gate=[asdict(c) for c in self.gate()], skipped=sorted(d.skipped.items(), key=lambda x: -x[1])[:6])


def _running(xs):
    s = 0.0
    for x in xs:
        s += x
        yield s
