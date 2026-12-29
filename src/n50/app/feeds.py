"""Connects live market data to the engine: Upstox alone, or Groww with Upstox for the footprint."""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import timedelta

from ..broker.base import BrokerError, Quote
from ..broker.groww import Groww
from ..broker.upstox import NIFTY_KEY, VIX_KEY, Upstox, UpstoxFeed
from ..context.options import Contract
from ..market.clock import in_session, ist_date
from ..market.model import Tick
from ..store import CandleStore, TickRecorder
from ..trade.pricing import ModelOptions
from .engine import FUT, Engine

log = logging.getLogger("n50.feeds")


class LiveOptions:
    """Real option chains and quotes. If a quote fails while a trade is open, falls back to a model price."""

    def __init__(self, source):
        self.source = source
        self._exp: dict[tuple, list] = {}
        self._q: dict[str, tuple[float, tuple[float, float]]] = {}
        self._model = ModelOptions()
        self.fallbacks = 0

    def expiries(self, underlying: str, now: float) -> list:
        """The next two for NIFTY, because the later one loses value more slowly. One for stocks."""
        d = ist_date(now)
        key = (underlying, d)
        if key not in self._exp:
            self._exp[key] = self.source.expiries(underlying)
        # Never the contract that expires today; for stocks also not the last day before, because they settle in shares.
        first = d + timedelta(days=1 if underlying == "NIFTY" else 2)
        return [e for e in self._exp[key] if e >= first][:2 if underlying == "NIFTY" else 1]

    def chain(self, underlying: str, spot: float, now: float) -> list[Contract]:
        out: list[Contract] = []
        try:
            for e in self.expiries(underlying, now):
                out += self._price(self.source.option_chain(underlying, e), spot)
        except BrokerError as x:
            log.warning("option chain: %s", x)
        return out

    def _price(self, chain: list[Contract], spot: float) -> list[Contract]:
        return [c for c in chain if c.bid and c.ask]

    def _fetch(self, c: Contract):
        raise NotImplementedError

    def quote(self, c: Contract, spot: float, now: float) -> tuple[float, float]:
        t, v = self._q.get(c.symbol, (0.0, (0.0, 0.0)))
        if time.monotonic() - t < 1.0:
            return v
        try:
            q = self._fetch(c)
            if not q.bid or not q.ask:
                raise BrokerError("no quotes in the book")
            v = (q.bid, q.ask)
        except BrokerError as x:
            self.fallbacks += 1
            log.warning("using a model price for %s: %s", c.symbol, x)
            if c.iv:
                self._model.iv = self._model.stock_iv = c.iv
            v = self._model.quote(c, spot, now)
        self._q[c.symbol] = (time.monotonic(), v)
        return v


class GrowwOptions(LiveOptions):
    def _price(self, chain, spot):
        near = sorted(chain, key=lambda c: abs(c.strike - spot))[:16]
        for c in sorted(near, key=lambda c: abs(abs(c.delta or 0) - 0.52))[:4]:  # quotes are limited, so check only likely picks
            try:
                q = self.source.quote(c.symbol, "FNO")
                c.bid, c.ask, c.ltp = q.bid or 0.0, q.ask or 0.0, q.price
            except BrokerError:
                c.oi = 0.0  # no quote means not tradeable
        return super()._price(chain, spot)

    def _fetch(self, c):
        return self.source.quote(c.symbol, "FNO")


class UpstoxOptions(LiveOptions):
    """Quotes come from the live connection once a contract is being watched, and by request before that."""

    def __init__(self, source, feed):
        super().__init__(source)
        self.feed = feed
        self.live: dict[str, Tick] = {}    # instrument key -> newest tick; written by the feed thread

    def _fetch(self, c):
        t = self.live.get(c.token)
        if t is None:
            self.feed.add({c.token: "OPT:" + c.token})
        elif t.bid and t.ask and time.time() - (t.recv_ts or 0) < 20:
            return Quote(c.symbol, t.ts, t.price, bid=t.bid, ask=t.ask)
        return self.source.quote_key(c.token)


def backfill(g, store: CandleStore, symbols: list[str], days: int, say=print) -> dict[str, list]:
    """Downloads missing 1-minute history and returns everything stored for the period."""
    now = time.time()
    since = now - days * 86400
    out = {}
    for n, s in enumerate(symbols):
        have = store.load(s, since)
        start = have[-1].end if have and have[0].start < since + 5 * 86400 else since
        say(f"history {n + 1}/{len(symbols)}: {s}")
        new = g.candles(s, 1, start, now)
        if new:
            store.save(s, new)
        out[s] = store.load(s, since)
    return out


class Feeds:
    """What both sources share: recording, status lines, repeated jobs, news and yearly highs."""

    def __init__(self, source, engine: Engine, news: bool = True, recorder: TickRecorder | None = None):
        self.g, self.e, self.news, self.rec = source, engine, news, recorder
        self._stop = threading.Event()

    def _tick(self, t: Tick) -> None:
        self.e.post(t)
        if self.rec:
            self.rec.add(t)

    def _jobs(self, *fs) -> None:
        for f in fs + (self._highs,) + ((self._news,) if self.news else ()):
            threading.Thread(target=self._loop, args=(f,), name=f.__name__, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        if self.rec:
            self.rec.close()

    def _say(self, name: str, s: str) -> None:
        self.e.tell(lambda: self.e.status.__setitem__(name, s))

    def _loop(self, f) -> None:
        name = f.__name__.strip("_")
        while not self._stop.is_set():
            pause = 5.0
            try:
                if in_session(time.time(), "FNO") or f == self._news:
                    pause = f()
                    self._say(name, "ok")
            except Exception as e:
                self._say(name, f"failing: {type(e).__name__}")
                log.warning("%s: %s", name, e)
            self._stop.wait(pause)

    def _chain(self) -> float:
        now, spot = time.time(), self.e.view.get("price")
        ex = self.e.options.expiries("NIFTY", now) if spot else None
        if ex:
            chain = self.g.option_chain("NIFTY", ex[0])
            self.e.tell(lambda: self.e.set_chain(chain, spot, now))
        return 60.0

    def _highs(self) -> float:
        """52-week highs, once at the start of the day."""
        now = time.time()
        for m in self.e.members:
            c = self.g.candles(m.symbol, 1440, now - 365 * 86400, now)
            if c:
                self.e.tell(lambda s=m.symbol, h=max(k.high for k in c): self.e.set_high(s, h))
        return 86400.0

    def _news(self) -> float:
        import requests

        from ..context.news import FEEDS

        got = {}
        for name, url in FEEDS.items():
            try:
                r = requests.get(url, timeout=10, headers={"User-Agent": "n50/0.1 (personal research)"})
                r.raise_for_status()
                got[name] = r.content
                self._say(name, "ok")
            except Exception as e:
                self._say(name, f"failing: {type(e).__name__}")
        for name, body in got.items():
            self.e.tell(lambda n=name, b=body: self._read(n, b))
        return 120.0

    def _read(self, name: str, body: bytes) -> None:
        """A page that arrives cut off or broken is left out and asked for again two minutes later. It must never stop the trading."""
        try:
            self.e.news.parse(body, name)
        except Exception as e:
            self.e.status[name] = f"failing: {type(e).__name__}"
            log.warning("%s could not be read: %s", name, e)


class UpstoxFeeds(Feeds):
    """Everything from one free connection: NIFTY, India VIX, 50 stocks, their futures and the NIFTY future."""

    def __init__(self, source, engine, feed, options, **kw):
        super().__init__(source, engine, **kw)
        self.feed, self.options = feed, options
        self._oi_at: dict[str, float] = {}

    def start(self) -> None:
        u = self.g
        names = {NIFTY_KEY: "NIFTY", VIX_KEY: "VIX", u.future_key("NIFTY"): FUT}
        for m in self.e.members:
            names[u.key(m.symbol)] = m.symbol
            try:
                names[u.future_key(m.symbol)] = "OI:" + m.symbol
            except BrokerError:
                log.warning("no future for %s", m.symbol)
        self.feed.start(names, self._route, lambda s: self._say("Upstox live feed", s))
        self._jobs(self._chain)

    def stop(self) -> None:
        self.feed.stop()
        super().stop()

    def _route(self, t: Tick) -> None:
        """Runs on the feed thread."""
        if t.symbol.startswith("OPT:"):
            self.options.live[t.symbol[4:]] = t
        elif t.symbol.startswith("OI:"):
            s, now = t.symbol[3:], time.time()
            if t.oi and now - self._oi_at.get(s, 0) > 10:
                self._oi_at[s] = now
                self.e.tell(lambda: self.e.set_oi(s, t.oi, None))
        elif t.symbol == "VIX":
            self.e.vix = t.price
        elif (t.recv_ts or t.ts) - t.ts < 300:  # the first message of a day can carry yesterday's last trade
            self._tick(t)


class LiveFeeds(Feeds):
    """Groww prices, with Upstox for the NIFTY footprint when its token is set."""

    def __init__(self, g: Groww, engine: Engine, **kw):
        super().__init__(g, engine, **kw)
        self.upstox = None

    def start(self) -> None:
        self.g.stream(list(self.e.runners), self._tick, lambda s: self._say("Groww prices", s))
        if os.environ.get("UPSTOX_ACCESS_TOKEN"):
            try:
                u = Upstox()
                key = u.future_key("NIFTY")
                self.upstox = UpstoxFeed()
                self.e.flow.quality = self.upstox.quality
                self.upstox.start({key: FUT}, self._tick, lambda s: self._say("Upstox footprint", s))
            except Exception as x:  # the estimate from Groww quotes takes over
                self.upstox = None
                self._say("Upstox footprint", f"not working: {type(x).__name__}")
        self._jobs(self._futures, self._interest, self._chain)

    def stop(self) -> None:
        self.g.stop()
        if self.upstox:
            self.upstox.stop()
        super().stop()

    def _futures(self) -> float:
        """NIFTY futures once a second. This is also the estimated footprint when Upstox is not set up."""
        r = self.g.near_future("NIFTY", ist_date(time.time()))
        q = self.g.quote(r["trading_symbol"], "FNO")
        if not self.upstox:
            self._tick(Tick(FUT, q.ts, q.price, q.volume, q.qty, q.bid, q.ask, q.oi, time.time()))
        return 1.0 if not self.upstox else 10.0

    def _interest(self) -> float:
        """One stock future every 1.5 seconds, so all 50 refresh in about 75 seconds."""
        self._n = getattr(self, "_n", -1) + 1
        s = self.e.members[self._n % len(self.e.members)].symbol
        r = self.g.near_future(s, ist_date(time.time()))
        q = self.g.quote(r["trading_symbol"], "FNO")
        self.e.tell(lambda: self.e.set_oi(s, q.oi, q.oi_prev))
        return 1.5
