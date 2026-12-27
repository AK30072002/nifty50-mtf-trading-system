"""Upstox as a free source of live prices, volume, order books, history and option chains. Data only.

Needs UPSTOX_ACCESS_TOKEN in .env. Use the read-only Analytics Token: Upstox gives it free for a year and
it cannot place orders. Upstox's own websocket helper switches off certificate checks, which would let
someone on the network read the token, so this file opens the connection itself with checks on and uses
the package only to decode messages.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import ssl
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable
from urllib.parse import quote as url_quote

from ..context.options import Contract
from ..market.clock import hours_for, in_session, ist_date
from ..market.model import ClosedCandle, Tick
from .base import BrokerError, Quote
from .ratelimit import RateLimiter

log = logging.getLogger("n50.upstox")
API = "https://api.upstox.com"
INSTRUMENTS = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
NIFTY_KEY, VIX_KEY = "NSE_INDEX|Nifty 50", "NSE_INDEX|India VIX"


def near_future_key(rows: list[dict], underlying: str, now: float) -> str:
    """Key of the nearest futures contract that has not expired."""
    f = [r for r in rows if r.get("instrument_type") == "FUT" and r.get("segment") == "NSE_FO"
         and r.get("underlying_symbol") == underlying and r.get("expiry", 0) / 1000 > now]
    if not f:
        raise BrokerError(f"Upstox lists no {underlying} future")
    return min(f, key=lambda r: r["expiry"])["instrument_key"]


class Upstox:
    """Requests for history, option chains and single quotes."""

    def __init__(self, token: str | None = None, cache: Path | None = None, session=None, limiter: RateLimiter | None = None, sleep=time.sleep):
        self.token = token or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not self.token:
            raise BrokerError("UPSTOX_ACCESS_TOKEN is missing. Put your Upstox Analytics Token in .env")
        if session is None:
            import requests

            session = requests.Session()
        self.http, self._sleep = session, sleep
        self.limit = limiter or RateLimiter((10, 1), (250, 60), (1500, 1800), reserve=0.2)
        self.cache = cache
        self._rows: list[dict] | None = None
        self._eq: dict[str, str] = {}

    def _get(self, path: str, urgent: bool = False, **params):
        for n in range(4):
            self.limit.acquire(urgent=urgent)
            try:
                r = self.http.get(API + path, params=params or None, timeout=10,
                                  headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
            except Exception as e:
                if n == 3:
                    raise BrokerError(f"Upstox could not be reached: {type(e).__name__}") from e
                self._sleep(0.5 * 2 ** n)
                continue
            if r.status_code in (401, 403):
                raise BrokerError("Upstox refused the token. Make a new Analytics Token and put it in .env")
            if r.status_code == 429:
                self.limit.back_off(2.0 * (n + 1))
                continue
            if r.status_code >= 500 and n < 3:
                self._sleep(0.5 * 2 ** n)
                continue
            if r.status_code != 200:
                raise BrokerError(f"Upstox answered {r.status_code} for {path.split('/NSE')[0]}")
            return r.json()["data"]
        raise BrokerError("Upstox is refusing requests because there were too many")

    # -- instruments ----------------------------------------------------------------------
    @property
    def rows(self) -> list[dict]:
        if self._rows is None:
            f = self.cache / f"upstox-{date.today()}.json.gz" if self.cache else None
            if f is not None and f.exists():
                raw = f.read_bytes()
            else:
                try:
                    r = self.http.get(INSTRUMENTS, timeout=60)
                    r.raise_for_status()
                except Exception as e:
                    raise BrokerError(f"could not download Upstox's instrument list ({type(e).__name__}). Check your internet connection") from e
                raw = r.content
                if f is not None:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    for old in f.parent.glob("upstox-*.json.gz"):
                        old.unlink()
                    f.write_bytes(raw)
            self._rows = json.loads(gzip.decompress(raw))
            self._eq = {r["trading_symbol"]: r["instrument_key"] for r in self._rows
                        if r.get("segment") == "NSE_EQ" and r.get("instrument_type") == "EQ"}
        return self._rows

    def key(self, symbol: str) -> str:
        if symbol == "NIFTY":
            return NIFTY_KEY
        self.rows  # noqa: B018  (loads the list)
        if symbol not in self._eq:
            raise BrokerError(f"{symbol} is not in Upstox's instrument list")
        return self._eq[symbol]

    def future_key(self, underlying: str) -> str:
        return near_future_key(self.rows, underlying, time.time())

    def _options(self, underlying: str) -> list[dict]:
        return [r for r in self.rows if r.get("segment") == "NSE_FO" and r.get("instrument_type") in ("CE", "PE")
                and r.get("underlying_symbol") == underlying]

    def expiries(self, underlying: str) -> list[date]:
        today = date.today()
        return sorted({d for r in self._options(underlying) if (d := ist_date(r["expiry"] / 1000)) >= today})

    # -- history --------------------------------------------------------------------------------
    def candles(self, symbol: str, minutes: int, start: float, end: float) -> list[ClosedCandle]:
        """Closed candles only, oldest first. Upstox allows one month of 1-minute candles per request."""
        key, unit = url_quote(self.key(symbol), safe=""), "days/1" if minutes >= 1440 else f"minutes/{minutes}"
        step = 3600 if minutes >= 1440 else 28
        a, stop, now = ist_date(start), ist_date(end), time.time()
        got: list[list] = []
        while a <= stop:
            b = min(a + timedelta(days=step - 1), stop)
            got += (self._get(f"/v3/historical-candle/{key}/{unit}/{b}/{a}") or {}).get("candles") or []
            a = b + timedelta(days=1)
        if stop == ist_date(now) and minutes < 1440:
            got += (self._get(f"/v3/historical-candle/intraday/{key}/{unit}") or {}).get("candles") or []
        out: dict[int, ClosedCandle] = {}
        for k in got:
            t = int(datetime.fromisoformat(k[0]).timestamp())
            e = t + minutes * 60
            if minutes >= 1440:
                h = hours_for(ist_date(t))
                t, e = h.open, h.cash_close
            elif not in_session(t):
                continue
            if e > now or t < start - 86400 or None in k[1:5]:
                continue
            out[t] = ClosedCandle(symbol, f"{minutes}m", t, e, *map(float, k[1:5]), float(k[5] or 0))
        return [out[t] for t in sorted(out)]

    # -- options and quotes ----------------------------------------------------------------------
    def option_chain(self, underlying: str, expiry: date) -> list[Contract]:
        info = {r["instrument_key"]: r for r in self._options(underlying)}
        end = hours_for(expiry).expiring_close
        out = []
        for row in self._get("/v2/option/chain", urgent=True, instrument_key=self.key(underlying), expiry_date=expiry.isoformat()) or []:
            for leg, call in (("call_options", True), ("put_options", False)):
                x = row.get(leg) or {}
                m, g, i = x.get("market_data") or {}, x.get("option_greeks") or {}, info.get(x.get("instrument_key"))
                if not m.get("ltp") or i is None:
                    continue
                iv = g.get("iv")
                out.append(Contract(i["trading_symbol"], underlying, float(row["strike_price"]), call, end, int(i["lot_size"]), float(m["ltp"]),
                                    float(m.get("bid_price") or 0), float(m.get("ask_price") or 0), float(m.get("oi") or 0), float(m.get("volume") or 0),
                                    (iv / 100 if iv > 3 else iv) if iv else None, g.get("delta") or None, g.get("gamma") or None, x["instrument_key"]))
        return out

    def quote_key(self, key: str) -> Quote:
        d = self._get("/v2/market-quote/quotes", urgent=True, instrument_key=key)
        q = next(iter(d.values()), None) if d else None
        if not q:
            raise BrokerError("Upstox sent no quote")
        book = q.get("depth") or {}
        best = lambda s: next((x["price"] for x in book.get(s) or [] if x.get("price")), None)  # noqa: E731
        return Quote(key, time.time(), float(q["last_price"]), q.get("volume"), None, best("buy"), best("sell"), q.get("oi"))


    def quotes(self, keys: list[str]) -> dict:
        """Full quotes of up to 500 instruments with one request."""
        return self._get("/v2/market-quote/quotes", instrument_key=",".join(keys)) or {}


def read_quotes(data: dict, names: dict[str, str], recv: float) -> list[Tick]:
    """The same ticks from quotes that were asked for, for the time when the live connection is refused."""
    out = []
    for q in data.values():
        name, price = names.get(q.get("instrument_token")), q.get("last_price")
        if name is None or not price:
            continue
        traded, change, book = float(q.get("last_trade_time") or 0) / 1000, q.get("net_change"), q.get("depth") or {}
        best = lambda s: next((x["price"] for x in book.get(s) or [] if x.get("price")), None)  # noqa: E731
        out.append(Tick(name, traded or recv, float(price), q.get("volume"), None, best("buy"), best("sell"), q.get("oi") or None, recv, q.get("average_price") or None,
                        q.get("total_buy_quantity") or None, q.get("total_sell_quantity") or None, round(price - change, 4) if change is not None else None))
    return out


def read_message(msg, names: dict[str, str], recv: float) -> list[Tick]:
    """Ticks from one decoded feed message. Works on the protobuf object, because this runs all day."""
    out = []
    for key, f in msg.feeds.items():
        name = names.get(key)
        if name is None or not f.HasField("fullFeed"):
            continue
        full = f.fullFeed
        if full.HasField("indexFF"):
            p = full.indexFF.ltpc
            if p.ltp:
                out.append(Tick(name, p.ltt / 1000 if p.ltt else recv, p.ltp, recv_ts=recv, prev_close=p.cp or None))
            continue
        m = full.marketFF
        p = m.ltpc
        if not p.ltp:
            continue
        q = m.marketLevel.bidAskQuote
        out.append(Tick(name, p.ltt / 1000 if p.ltt else recv, p.ltp, float(m.vtt) if m.vtt else None, float(p.ltq) or None,
                        (q[0].bidP or None) if q else None, (q[0].askP or None) if q else None, m.oi or None, recv,
                        m.atp or None, m.tbq or None, m.tsq or None, p.cp or None))
    return out


def _why(r) -> str:
    """What Upstox says, never with the token. On GitHub, where anyone may read the log, only the code of the error."""
    try:
        return "; ".join(str(e.get("errorCode" if os.environ.get("GITHUB_ACTIONS") else "message")) for e in r.json().get("errors") or []) or f"answer {r.status_code}"
    except ValueError:
        return f"answer {r.status_code}"


class UpstoxFeed:
    """The live connection. Instruments can be added while it runs.

    If Upstox refuses it, for example because no trading segment of the account is active, the same instruments are read as quotes
    every two seconds, which stays inside the limits on requests. The live connection is tried again every five minutes."""

    quality = "broker ticks"
    EVERY, AGAIN = 2.0, 300.0

    def __init__(self, token: str | None = None, source: Upstox | None = None):
        self.source = source
        self.token = token or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not self.token:
            raise BrokerError("UPSTOX_ACCESS_TOKEN is missing")
        self.names: dict[str, str] = {}
        self._stop = threading.Event()
        self._ws = None
        self._lock = threading.Lock()

    @staticmethod
    def _ask(keys: list[str]) -> bytes:
        return json.dumps({"guid": uuid.uuid4().hex, "method": "sub", "data": {"mode": "full", "instrumentKeys": keys}}).encode()

    def add(self, names: dict[str, str]) -> None:
        with self._lock:
            new = [k for k in names if k not in self.names]
            self.names = {**self.names, **names}
            if self._ws is not None and new:
                try:
                    self._ws.send(self._ask(new))
                except Exception as e:  # the reconnect asks for every name again
                    log.warning("could not add instruments: %s", e)

    def start(self, names: dict[str, str], on_tick: Callable[[Tick], None], on_status: Callable[[str], None] = lambda s: None) -> None:
        """names maps an Upstox instrument key, such as NSE_FO|12345, to the name used here."""
        self.add(names)
        threading.Thread(target=self._run, args=(on_tick, on_status), name="upstox-feed", daemon=True).start()

    def _run(self, on_tick, on_status) -> None:
        import requests
        from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb
        from websockets.sync.client import connect

        wait = 1.0
        while not self._stop.is_set():
            try:
                r = requests.get(API + "/v3/feed/market-data-feed/authorize", timeout=10,
                                 headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
                if r.status_code in (401, 403):
                    self._poll(on_tick, on_status, _why(r))
                    continue
                r.raise_for_status()
                url = r.json()["data"]["authorized_redirect_uri"]
                if not url.startswith("wss://"):
                    raise BrokerError("Upstox sent an address without encryption")
                with connect(url, ssl=ssl.create_default_context(), max_size=None) as ws:
                    with self._lock:
                        self._ws = ws
                        ws.send(self._ask(list(self.names)))
                    on_status("connected")
                    wait = 1.0
                    while not self._stop.is_set():
                        raw = ws.recv(timeout=30)
                        for t in read_message(pb.FeedResponse.FromString(raw), self.names, time.time()):
                            on_tick(t)
            except Exception as e:
                log.warning("upstox feed: %s: %s", type(e).__name__, e)
                on_status(f"reconnecting ({type(e).__name__})")
                self._stop.wait(wait)
                wait = min(wait * 2, 30)
            finally:
                self._ws = None

    def _poll(self, on_tick, on_status, why: str) -> None:
        """Quotes for a while instead of the live connection."""
        end, said = time.time() + self.AGAIN, ""
        while time.time() < end and not self._stop.is_set():
            began = time.time()
            try:
                if self.source is None:
                    raise BrokerError("no quotes here")
                keys = list(self.names)
                for i in range(0, len(keys), 400):
                    for t in read_quotes(self.source.quotes(keys[i:i + 400]), self.names, time.time()):
                        on_tick(t)
                now = f"quotes every {self.EVERY:g} seconds, because the live feed was refused: {why}"
            except BrokerError as e:
                now = f"refused: {why}. Quotes: {e}"
            if now != said:
                said = now
                on_status(now)
            self._stop.wait(max(0.2, self.EVERY - (time.time() - began)) if now.startswith("quotes") else 30.0)

    def stop(self) -> None:
        self._stop.set()
