"""One worker thread owns all trading state. Feeds, news and the web page only post messages to it."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import asdict
from typing import Callable

from ..config import Settings
from ..context.breadth import BreadthEngine
from ..context.flow import Footprint
from ..context.news import NewsEngine
from ..context.options import ChainView, read_chain, realised_vol
from ..market.clock import hours_for, in_session, is_trading_day, ist_date, to_ist
from ..market.model import TIMEFRAMES, ClosedCandle, Tick
from ..market.universe import members
from ..research.scoring import SignalScorer
from ..risk.gate import evaluate
from ..risk.probability import TrackRecord, path_odds, wilson
from ..signals.pipeline import SymbolPipeline
from ..store import Journal
from ..trade.desk import Desk, Position
from ..trade.pricing import OptionSource
from ..trade.runner import Runner

log = logging.getLogger("n50.engine")
FUT = "NIFTY-FUT"
STALE = 15.0


class Engine:
    def __init__(self, cfg: Settings, options: OptionSource, journal: Journal, *, day, label: str,
                 flow_quality: str = "estimate", news: NewsEngine | None = None, broker=None, clock: Callable[[], float] = time.time):
        self.cfg, self.options, self.journal, self.label = cfg, options, journal, label
        self.now = clock
        self.mode = "live" if broker else ("demo" if label.startswith("Demo") else "paper")
        self.members = members(day)
        self.breadth = BreadthEngine(self.members, cfg.breadth_need)
        self.news = news or NewsEngine(self.members)
        self.flow = Footprint(quality=flow_quality)
        self.desk = Desk(cfg, options, breadth=self.breadth, news=self.news, broker=broker,
                         final_check=lambda s, side: self.runners[s].pipe.confirm.final_check(side), on_event=self._event)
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
                if s == "NIFTY":
                    self.scorer.on_minute(c, r.pipe.signals())
            r._seen = r.pipe.engines["5m"].candles[-1].end if r.pipe.engines["5m"].candles else 0
            self._sync(s)

    def restore(self, now: float) -> None:
        trades = self.journal.trades(self.mode)
        self.desk.restore(trades, self.journal.load_open(self.mode), now)
        for t in trades:
            self.record.add(t.strategy, t.win, t.net)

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
        r.tick(t)
        st = self.breadth.stocks.get(t.symbol)
        if st is not None:
            st.last = t.price
        if ones and ones[-1].end != before:
            self._minute(t.symbol, ones[-1])

    def _minute(self, s: str, c: ClosedCandle) -> None:
        self._sync(s)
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

    def _clock(self, now: float) -> None:
        for s, r in self.runners.items():
            ones = r.pipe.engines["1m"].candles
            before = ones[-1].end if ones else 0
            r.clock(now)
            if ones and ones[-1].end != before:
                self._minute(s, ones[-1])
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

    def _event(self, kind: str, data: dict) -> None:
        now = self.now()
        if not (kind == "skip" and str(data.get("why", "")).startswith("another trade")):  # counted, but too many to list
            self.events.appendleft({"ts": now, "kind": kind, **{k: data.get(k) for k in ("symbol", "side", "strategy", "why", "reason", "net", "contract")}})
        self.journal.event(kind, data, now)
        if kind == "close":
            self.journal.trade(self.mode, data)
            self.record.add(data["strategy"], data["net"] > 0, data["net"])
        if kind in ("open", "close"):
            self.journal.save_open(self.mode, self.desk.open)

    # -- what the page shows --------------------------------------------------------------
    def gate(self) -> list:
        trades = [dict(net=t.net, day=t.day, paper_only=t.paper_only) for t in self.desk.trades]
        return evaluate(trades, self.cfg.risk.capital, self.cfg.gate)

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
        row = lambda c: [c.start, c.open, c.high, c.low, c.close]  # noqa: E731
        return dict(symbol=symbol, tf=tf, closed=[row(c) for c in list(p.engines[tf].candles)[-90:]], running=row(r) if r else None,
                    levels={k: v for k, v in dict(prev_high=lv.prev_high, prev_low=lv.prev_low, or_high=lv.or_high, or_low=lv.or_low,
                                                  va_high=lv.prev_area.high if lv.prev_area else None,
                                                  va_low=lv.prev_area.low if lv.prev_area else None).items() if v is not None})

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
        rv = realised_vol([c.close for c in n.engines["5m"].candles], 300)
        day = ist_date(now)
        return dict(
            loading=False, label=self.label, mode=self.mode, now=now, clock=to_ist(now).strftime("%d %b %Y, %H:%M:%S"),
            session="open" if in_session(now, "FNO") else ("closed" if is_trading_day(day) else "holiday"),
            halted=d.halted, status=dict(self.status), quality=self.flow.quality,
            price=n.last_price, prev_close=lv.prev_close, vwap=lv.vwap if any(c.volume for c in lv.minutes[-5:]) else None, future=self.future,
            ladder=n.confirm.stage(), ladder_cancelled=n.confirm.cancelled[-3:],
            breadth=None if b is None else dict(up=b.up, down=b.down, advancers=b.advancers, decliners=b.decliners,
                                                concentration=b.concentration, sectors=b.sectors),
            stocks=[dict(symbol=s.member.symbol, name=s.member.name, sector=s.member.sector, weight=round(s.member.weight, 2), last=s.last,
                         change=s.change, below_high=100 * (s.last / s.high52 - 1) if s.high52 and s.last else None, conviction=round(c), trend=s.trend, vwap=s.vwap, build_up=s.build_up) for s, c in self.breadth.ranked()],
            chain=asdict(self.chain_view) if self.chain_view else None, realised_vol=rv,
            footprint=[dict(start=f.start, delta=f.delta, bought=f.bought, sold=f.sold, high=f.high, low=f.low,
                            cells=sorted(([p, *c] for p, c in f.cells.items()), reverse=True)) for f in list(self.flow.bars)[-6:]],
            big_trades=self.flow.big_trades(6),
            news=[dict(title=i.title, source=i.source, seen=i.seen, symbols=i.symbols, score=round(i.score, 2))
                  for i in sorted(tuple(self.news.items.values()), key=lambda i: -i.seen)[:12]],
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
