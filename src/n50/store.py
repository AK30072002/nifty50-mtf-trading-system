"""Saved candles (Parquet) and the trade journal (SQLite)."""
from __future__ import annotations

import gzip
import json
import queue
import sqlite3
import threading
import time
from dataclasses import asdict, fields
from pathlib import Path

import pandas as pd

from .context.options import Contract
from .market.clock import ist_date
from .market.model import ClosedCandle, Side, Tick
from .signals.idea import Idea
from .trade.desk import Position, Trade


class CandleStore:
    COLS = ["start", "end", "open", "high", "low", "close", "volume"]

    def __init__(self, root: Path):
        self.root = Path(root) / "candles"

    def _path(self, symbol: str) -> Path:
        return self.root / f"{symbol.replace('&', '_and_')}.parquet"

    def load(self, symbol: str, since: float = 0) -> list[ClosedCandle]:
        p = self._path(symbol)
        if not p.exists():
            return []
        d = pd.read_parquet(p)
        d = d[d.start >= since]
        return [ClosedCandle(symbol, "1m", int(a), int(b), *map(float, r)) for a, b, *r in d[self.COLS].itertuples(index=False)]

    def save(self, symbol: str, candles: list[ClosedCandle]) -> int:
        p = self._path(symbol)
        new = pd.DataFrame([[getattr(c, k) for k in self.COLS] for c in candles], columns=self.COLS)
        if p.exists():
            new = pd.concat([pd.read_parquet(p), new])
        new = new.drop_duplicates("start", keep="last").sort_values("start")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        new.to_parquet(tmp, index=False)
        tmp.replace(p)
        return len(new)

    @staticmethod
    def from_csv(path: str | Path, symbol: str) -> list[ClosedCandle]:
        """Reads 1-minute history from a CSV with a date/time column and open, high, low, close."""
        from .market.clock import IST, in_session

        d = pd.read_csv(path)
        d.columns = [str(c).strip().lower() for c in d.columns]
        tcol = next((c for c in ("datetime", "date", "timestamp", "time") if c in d), None)
        if tcol is None or not {"open", "high", "low", "close"} <= set(d):
            raise ValueError("the CSV needs a date column and open, high, low, close columns")
        t = d["date"].astype(str) + " " + d["time"].astype(str) if {"date", "time"} <= set(d) else d[tcol]
        t = pd.to_datetime(t, format="mixed", dayfirst=not str(t.iloc[0])[:4].isdigit())
        t = t.dt.tz_localize(IST) if t.dt.tz is None else t.dt.tz_convert(IST)
        sec = (t.astype("int64") // (10**9 if t.dtype.unit == "ns" else {"us": 10**6, "ms": 10**3, "s": 1}[t.dtype.unit])).to_numpy()
        vol = d["volume"].fillna(0).to_numpy() if "volume" in d else [0.0] * len(d)
        out = {}
        for s, o, h, l, c, v in zip(sec, d.open, d.high, d.low, d.close, vol):
            s = int(s) // 60 * 60
            if in_session(s, "CASH") and o == o and c == c:
                out[s] = ClosedCandle(symbol, "1m", s, s + 60, float(o), float(h), float(l), float(c), float(v))
        return [out[k] for k in sorted(out)]


class Journal:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, data TEXT);
                CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, mode TEXT, data TEXT);
                CREATE TABLE IF NOT EXISTS scores(id INTEGER PRIMARY KEY, mode TEXT, strategy TEXT, day TEXT, r REAL);
                CREATE TABLE IF NOT EXISTS open_positions(id INTEGER PRIMARY KEY, mode TEXT, data TEXT);
            """)
            self._db.commit()

    def event(self, kind: str, data: dict, ts: float | None = None) -> None:
        self._do("INSERT INTO events(ts,kind,data) VALUES(?,?,?)", (ts or time.time(), kind, json.dumps(data, default=str)))

    def trade(self, mode: str, t: dict) -> None:
        self._do("INSERT INTO trades(mode,data) VALUES(?,?)", (mode, json.dumps(t)))

    def trades(self, mode: str) -> list[Trade]:
        names = {f.name for f in fields(Trade)}
        with self._lock:
            rows = self._db.execute("SELECT data FROM trades WHERE mode=? ORDER BY id", (mode,)).fetchall()
        return [Trade(**{k: v for k, v in json.loads(r[0]).items() if k in names}) for r in rows]

    def score(self, mode: str, strategy: str, day: str, r: float) -> None:
        self._do("INSERT INTO scores(mode,strategy,day,r) VALUES(?,?,?,?)", (mode, strategy, day, r))

    def scores(self, mode: str) -> list[tuple[str, str, float]]:
        with self._lock:
            return self._db.execute("SELECT strategy,day,r FROM scores WHERE mode=? ORDER BY id", (mode,)).fetchall()

    def save_open(self, mode: str, positions: list[Position]) -> None:
        with self._lock:
            self._db.execute("DELETE FROM open_positions WHERE mode=?", (mode,))
            self._db.executemany("INSERT INTO open_positions(mode,data) VALUES(?,?)",
                                 [(mode, json.dumps(asdict(p), default=int)) for p in positions])
            self._db.commit()

    def load_open(self, mode: str) -> list[Position]:
        with self._lock:
            rows = self._db.execute("SELECT data FROM open_positions WHERE mode=?", (mode,)).fetchall()
        out = []
        for (r,) in rows:
            d = json.loads(r)
            i = d.pop("idea")
            i["side"], i["reasons"] = Side(i["side"]), tuple(i["reasons"])
            out.append(Position(idea=Idea(**i), contract=Contract(**d.pop("contract")), **d))
        return out

    def _do(self, sql: str, args: tuple) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()


class TickRecorder:
    """Saves every price update with its arrival time, one compressed file per day."""

    def __init__(self, root: Path):
        self.root = Path(root) / "ticks"
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()

    def add(self, t: Tick) -> None:
        self._q.put(t)

    def close(self) -> None:
        self._q.put(None)
        self._thread.join(10)

    def _run(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        f, day = None, None
        while (t := self._q.get()) is not None:
            d = ist_date(t.ts)
            if d != day:
                if f:
                    f.close()
                f, day = gzip.open(self.root / f"{d}.jsonl.gz", "at", encoding="utf-8"), d
            f.write(json.dumps([t.symbol, t.ts, t.price, t.volume_total, t.qty, t.bid, t.ask, t.oi, t.recv_ts, t.vwap, t.buy_orders, t.sell_orders, t.prev_close]) + "\n")
        if f:
            f.close()

    @staticmethod
    def read(path: str | Path):
        """Ticks in the order they arrived. A file cut off by a crash is read up to the cut."""
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    yield Tick(*json.loads(line))
        except (EOFError, json.JSONDecodeError):
            return
