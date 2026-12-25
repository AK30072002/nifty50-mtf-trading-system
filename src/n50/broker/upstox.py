"""Upstox as a free source of trade size and quotes, for the live footprint. Data only: no order calls.

Needs UPSTOX_ACCESS_TOKEN in .env. A read-only Analytics Token, which Upstox gives free for a year,
is the safest kind to use because it cannot place orders. Upstox's own websocket helper switches off certificate checks,
which would let someone on the network read the token, so this file opens the connection itself
with checks on and uses the package only to decode messages.
"""
from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import uuid
from typing import Callable

from ..market.model import Tick
from .base import BrokerError

log = logging.getLogger("n50.upstox")
INSTRUMENTS = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
AUTHORIZE = "https://api.upstox.com/v3/feed/market-data-feed/authorize"


def near_future_key(rows: list[dict], underlying: str, now: float) -> str:
    """Key of the nearest futures contract that has not expired."""
    f = [r for r in rows if r.get("instrument_type") == "FUT" and r.get("segment") == "NSE_FO"
         and r.get("underlying_symbol") == underlying and r.get("expiry", 0) / 1000 > now]
    if not f:
        raise BrokerError(f"Upstox lists no {underlying} future")
    return min(f, key=lambda r: r["expiry"])["instrument_key"]


def find_future(underlying: str = "NIFTY") -> str:
    import gzip

    import requests

    r = requests.get(INSTRUMENTS, timeout=30)
    r.raise_for_status()
    return near_future_key(json.loads(gzip.decompress(r.content)), underlying, time.time())


def parse(feeds: dict, names: dict[str, str], recv: float) -> list[Tick]:
    """Ticks from one decoded message in 'full' mode."""
    out = []
    for key, f in feeds.items():
        full = (f.get("fullFeed") or {})
        m = full.get("marketFF") or full.get("indexFF") or {}
        p = m.get("ltpc") or {}
        if key not in names or p.get("ltp") is None:
            continue
        book = (m.get("marketLevel") or {}).get("bidAskQuote") or [{}]
        num = lambda x: float(x) if x not in (None, "") else None  # noqa: E731
        out.append(Tick(names[key], int(p.get("ltt") or recv * 1000) / 1000, float(p["ltp"]), num(m.get("vtt")), num(p.get("ltq")),
                        num(book[0].get("bidP")) or None, num(book[0].get("askP")) or None, num(m.get("oi")), recv))
    return out


class UpstoxFeed:
    quality = "broker ticks"

    def __init__(self, token: str | None = None):
        self.token = token or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not self.token:
            raise BrokerError("UPSTOX_ACCESS_TOKEN is not set")
        self._stop = threading.Event()

    def start(self, names: dict[str, str], on_tick: Callable[[Tick], None], on_status: Callable[[str], None] = lambda s: None) -> None:
        """names maps an Upstox instrument key, such as NSE_FO|12345, to the name used here."""
        threading.Thread(target=self._run, args=(names, on_tick, on_status), name="upstox-feed", daemon=True).start()

    def _run(self, names, on_tick, on_status) -> None:
        import requests
        from google.protobuf import json_format
        from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb
        from websockets.sync.client import connect

        wait = 1.0
        while not self._stop.is_set():
            try:
                r = requests.get(AUTHORIZE, headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"}, timeout=10)
                if r.status_code == 401:
                    on_status("Upstox sign-in has expired; make a new access token")
                    return
                r.raise_for_status()
                url = r.json()["data"]["authorized_redirect_uri"]
                with connect(url, ssl=ssl.create_default_context(), max_size=None) as ws:
                    ws.send(json.dumps({"guid": uuid.uuid4().hex, "method": "sub",
                                        "data": {"mode": "full", "instrumentKeys": list(names)}}).encode())
                    on_status("connected")
                    wait = 1.0
                    while not self._stop.is_set():
                        msg = ws.recv(timeout=30)
                        d = json_format.MessageToDict(pb.FeedResponse.FromString(msg))
                        for t in parse(d.get("feeds") or {}, names, time.time()):
                            on_tick(t)
            except Exception as e:
                on_status(f"reconnecting ({type(e).__name__})")
                self._stop.wait(wait)
                wait = min(wait * 2, 30)

    def stop(self) -> None:
        self._stop.set()
