"""What the test has written into its journal, and the public 1-minute candles of NIFTY and the 50 stocks. No login, no token."""
from __future__ import annotations

import gzip
import json
import sqlite3
import time
import urllib.request
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from n50.market.clock import in_session, ist_date

from .names import NIFTY, STOCKS

API = "https://api.upstox.com/v3/historical-candle"
LIST = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
BEFORE = 24                                 # days of candles before the test


def empty() -> dict:
    return dict(test="", began=0.0, seen=0.0, news=[], calendar=[], keys={}, events=[], candles={}, vix=[])


def load(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else empty()


def save(a: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(a, separators=(",", ":"), ensure_ascii=False).encode(), 9, mtime=0))


def add_journal(a: dict, path: Path, test: str) -> None:
    """The journal keeps everything, so it is simply read again each time."""
    if a["test"] and a["test"] != test:
        raise SystemExit(f"The notes are about {a['test']}, but the results are of {test}.")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    a["events"] = [dict(ts=ts, kind=k, **{q: v for q, v in json.loads(d).items() if q not in ("ts", "kind")}) for ts, k, d in db.execute("SELECT ts,kind,data FROM events ORDER BY id") if k in ("idea", "skip", "open", "close")]
    first, last = db.execute("SELECT min(ts),max(ts) FROM events").fetchone()
    db.close()
    a["test"], a["began"], a["seen"] = test, a["began"] or first or 0.0, last or 0.0


def _get(url: str) -> bytes:
    for n in range(3):
        try:
            r = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; paper-trading notes)"})
            with urllib.request.urlopen(r, timeout=30) as f:
                return f.read()
        except OSError:
            if n == 2:
                raise
            time.sleep(2 * 2 ** n)
    raise AssertionError


def add_candles(a: dict, now: float, get=_get, wait: float = 0.12) -> list[str]:
    wrong, today = [], ist_date(now)
    if len(a["keys"]) < 45:
        rows = json.loads(gzip.decompress(get(LIST)))
        a["keys"] = {r["trading_symbol"]: r["instrument_key"] for r in rows if r.get("segment") == "NSE_EQ" and r.get("instrument_type") == "EQ" and r["trading_symbol"] in STOCKS}
    first = ist_date(a["began"]) - timedelta(days=BEFORE)
    for k, key in {NIFTY: "NSE_INDEX|Nifty 50", **a["keys"]}.items():
        have = a["candles"].get(k, [])
        since = ist_date(have[-1][0]) if have else first if k == NIFTY else ist_date(a["began"]) - timedelta(days=12)
        got: dict[int, list] = {}
        try:
            for url in ([f"{API}/{quote(key, safe='')}/minutes/1/{today - timedelta(days=1)}/{since}"] if since < today else []) + [f"{API}/intraday/{quote(key, safe='')}/minutes/1"]:
                for t, o, h, l, c, v, *_ in (json.loads(get(url)).get("data") or {}).get("candles") or []:  # noqa: E741
                    s = int(datetime.fromisoformat(t).timestamp())
                    if in_session(s) and s + 60 <= now and None not in (o, h, l, c):
                        got[s] = [s, o, h, l, c, round((v or 0) * c)]
                time.sleep(wait)
        except (OSError, ValueError, KeyError) as x:
            wrong.append(f"candles of {k}: {type(x).__name__}")
        a["candles"][k] = sorted(({r[0]: r for r in have} | got).values())
    return wrong


def add_vix(a: dict, now: float, get=_get) -> list[str]:
    """India VIX by the minute, from the same public pages."""
    have, today, key = a.setdefault("vix", []), ist_date(now), quote("NSE_INDEX|India VIX", safe="")
    since = ist_date(have[-1][0]) if have else ist_date(a["began"]) - timedelta(days=12)
    got = {}
    try:
        for url in ([f"{API}/{key}/minutes/1/{today - timedelta(days=1)}/{since}"] if since < today else []) + [f"{API}/intraday/{key}/minutes/1"]:
            for r in (json.loads(get(url)).get("data") or {}).get("candles") or []:
                s = int(datetime.fromisoformat(r[0]).timestamp())
                if in_session(s) and s + 60 <= now and r[4]:
                    got[s] = [s, float(r[4])]
    except (OSError, ValueError, KeyError) as x:
        return [f"India VIX: {type(x).__name__}"]
    finally:
        a["vix"] = sorted(({r[0]: r for r in have} | got).values())
    return []


class Orders:
    """Who was in a hurry. The test does not save its order flow, so this is an estimate: rupees traded in rising minutes against falling minutes,
    of the 50 stocks together for NIFTY, of the stock itself for a stock."""

    def __init__(self, candles: dict, k: str):
        use = [candles.get(s, []) for s in STOCKS] if k == NIFTY else [candles.get(k, [])]
        up: dict[int, float] = {}
        tot: dict[int, float] = {}
        for rows in use:
            last = None
            for t, o, _, _, c, v in rows:
                d = c - (last if last is not None and int(t) % 86400 != 13500 else o)
                up[t] = up.get(t, 0.0) + v * ((d > 0) - (d < 0))
                tot[t] = tot.get(t, 0.0) + v
                last = c
        self.t = sorted(tot)
        self.up, self.tot = [up[t] for t in self.t], [tot[t] for t in self.t]
        self.p = {r[0]: (r[2] + r[3] + r[4]) / 3 for r in candles.get(k, [])}
        self.snaps: dict = {}

    def share(self, ts: float, minutes: int) -> float | None:
        i, j = bisect_left(self.t, ts - minutes * 60 - 59), bisect_right(self.t, ts - 60)
        s = sum(self.tot[i:j])
        return sum(self.up[i:j]) / s if s else None

    def average(self, ts: float) -> float | None:
        """The day's average price so far, weighted by the rupees traded."""
        day = int((ts + 19800) // 86400) * 86400 - 19800
        i, j = bisect_left(self.t, day), bisect_right(self.t, ts - 60)
        x = [(self.p[t], v) for t, v in zip(self.t[i:j], self.tot[i:j]) if t in self.p]
        s = sum(v for _, v in x)
        return sum(p * v for p, v in x) / s if s else None


class Breadth:
    """How much of NIFTY, by weight, went up in the last quarter of an hour."""

    def __init__(self, candles: dict):
        self.c = {s: ([r[0] for r in v], [r[4] for r in v]) for s in STOCKS if (v := candles.get(s))}

    def up(self, ts: float, minutes: int = 15) -> float | None:
        a = b = 0.0
        for s, (t, c) in self.c.items():
            i, j = bisect_right(t, ts - 60 - minutes * 60) - 1, bisect_right(t, ts - 60) - 1
            if i >= 0 and j > i and c[i] != c[j]:
                b += STOCKS[s].weight
                a += STOCKS[s].weight * (c[j] > c[i])
        return a / b if b > 50 else None


def day_start(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()
