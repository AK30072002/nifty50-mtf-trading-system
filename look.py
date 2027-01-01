"""Old one-minute candles with open interest: indices, futures, options that still run, 50 stocks, commodities, crypto. Public prices, no token."""
import csv, gzip, json, sys, time, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, date
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from league.data import LISTS, UPSTOX, DELTA, GOODS, Crypto, fetch, number
from league.clock import IST
out = Path("hist"); out.mkdir()
today = date(2027, 1, 1)
lock, last = Lock(), [0.0]
bad = []
def get(url):
    for i in range(4):
        with lock:
            time.sleep(max(0, last[0] + 0.17 - time.time())); last[0] = time.time()
        try: return json.loads(fetch(url))
        except Exception as e:
            err = f"{type(e).__name__} {str(e)[:80]}"; time.sleep(2 * i + 1)
    bad.append((url[-90:], err)); return {}
def months(a, b):
    while a <= b:
        n = (a.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield a, min(b, n - timedelta(days=1)); a = n
def candles(key, a, b=today, live=True):
    k, got = quote(key, safe=""), {}
    urls = [f"{UPSTOX}/v3/historical-candle/{k}/minutes/1/{y}/{x}" for x, y in months(a, b)] + ([f"{UPSTOX}/v3/historical-candle/intraday/{k}/minutes/1"] if live else [])
    for u in urls:
        for c in (get(u).get("data") or {}).get("candles") or []: got[int(datetime.fromisoformat(c[0]).timestamp())] = c
    return [[t, *got[t][1:7]] for t in sorted(got)]
def write(name, rows):
    with gzip.open(out / f"{name}.csv.gz", "wt") as f: csv.writer(f).writerows(rows)
    return f"{name} {len(rows)} " + (f"{datetime.fromtimestamp(rows[0][0], IST):%d %b %y %H:%M} .. {datetime.fromtimestamp(rows[-1][0], IST):%d %b %H:%M}" if rows else "")
L = {x: json.loads(gzip.decompress(fetch(LISTS.format(x), None, 4, 60))) for x in ("NSE", "BSE", "MCX")}
E = lambda r: datetime.fromtimestamp(r["expiry"] / 1000, IST).date()
fo = [r for x in ("NSE", "BSE", "MCX") for r in L[x] if r.get("segment") in ("NSE_FO", "BSE_FO", "MCX_FO")]
jobs = []
spot = {}
for r in fo: spot.setdefault(r["underlying_symbol"], r["underlying_key"])
for u in ("NIFTY", "BANKNIFTY"): jobs.append((f"S_{u}", spot[u], date(2023, 1, 1), True))
for u in ("SENSEX", "FINNIFTY", "MIDCPNIFTY"): jobs.append((f"S_{u}", spot[u], date(2026, 10, 1), True))
def futs(u): return sorted((r for r in fo if r["underlying_symbol"] == u and r["instrument_type"] == "FUT" and E(r) > date(2027, 1, 2)), key=E)
for u in ("NIFTY", "BANKNIFTY", "SENSEX"):
    for i, r in enumerate(futs(u)[:2]): jobs.append((f"F_{u}_{i}_{E(r)}", r["instrument_key"], date(2026, 10, 1), True))
def opts(u, end, lo, hi, step): return [r for r in fo if r["underlying_symbol"] == u and r["instrument_type"] in ("CE", "PE") and E(r) == end and lo <= r["strike_price"] <= hi and r["strike_price"] % step == 0]
ends = sorted({E(r) for r in fo if r["underlying_symbol"] == "NIFTY" and r["instrument_type"] == "CE"}); print("NIFTY ends", ends[:12])
month = next(x for x in ends if x >= date(2027, 1, 24)); print("month", month)
P = {u: float(candles(spot[u], date(2026, 12, 31))[-1][4]) for u in ("NIFTY", "BANKNIFTY")}; print(P)
for r in opts("NIFTY", month, P["NIFTY"] - 1300, P["NIFTY"] + 1300, 100): jobs.append((f"O_NIFTY_{month}_{r['strike_price']:g}_{r['instrument_type']}", r["instrument_key"], date(2026, 11, 1), True))
for end in ends[:2]:
    for r in opts("NIFTY", end, P["NIFTY"] - 500, P["NIFTY"] + 500, 50): jobs.append((f"O_NIFTY_{end}_{r['strike_price']:g}_{r['instrument_type']}", r["instrument_key"], date(2026, 12, 1), True))
bm = min(E(r) for r in fo if r["underlying_symbol"] == "BANKNIFTY" and r["instrument_type"] == "CE" and E(r) > date(2027, 1, 20))
for r in opts("BANKNIFTY", bm, P["BANKNIFTY"] - 2500, P["BANKNIFTY"] + 2500, 500): jobs.append((f"O_BANKNIFTY_{bm}_{r['strike_price']:g}_{r['instrument_type']}", r["instrument_key"], date(2026, 11, 1), True))
S = "RELIANCE HDFCBANK ICICIBANK SBIN INFY TCS AXISBANK KOTAKBANK LT ITC BHARTIARTL BAJFINANCE MARUTI M&M TATASTEEL HINDALCO JSWSTEEL SUNPHARMA NTPC POWERGRID ONGC COALINDIA TITAN HINDUNILVR ADANIENT ADANIPORTS WIPRO HCLTECH TECHM ULTRACEMCO CIPLA DRREDDY EICHERMOT BAJAJFINSV INDUSINDBK TRENT BEL JIOFIN SHRIRAMFIN GRASIM".split()
for u in S:
    if u not in spot or not futs(u): print("missing", u); continue
    jobs.append((f"S_{u}", spot[u], date(2026, 11, 1), True)); jobs.append((f"F_{u}_0", futs(u)[0]["instrument_key"], date(2026, 11, 1), True))
for u in S[:10]:
    if u not in spot: continue
    c = candles(spot[u], date(2026, 12, 31)); p = c[-1][4] if c else 0
    rs = [r for r in fo if r["underlying_symbol"] == u and r["instrument_type"] in ("CE", "PE") and E(r) == E(futs(u)[0])]
    ks = sorted(sorted({r["strike_price"] for r in rs}, key=lambda k: abs(k - p))[:7])
    for r in rs:
        if r["strike_price"] in ks: jobs.append((f"O_{u}_{E(r)}_{r['strike_price']:g}_{r['instrument_type']}", r["instrument_key"], date(2026, 12, 1), False))
for u in GOODS:
    f = sorted((r for r in fo if r["underlying_symbol"] == u and r["instrument_type"] == "FUT"), key=E)
    for i, r in enumerate(f[:2]): jobs.append((f"F_{u}_{i}", r["instrument_key"], date(2026, 9, 1), True))
json.dump([dict(name=j[0], lot=next((r.get("lot_size") for r in fo if r["instrument_key"] == j[1]), None)) for j in jobs], open(out / "lots.json", "w"))
print(len(jobs), "jobs", flush=True)
with ThreadPoolExecutor(6) as p:
    for s in p.map(lambda j: write(j[0], candles(j[1], j[2], today, j[3])), jobs): print(s, flush=True)
# crypto: price and buyers in a hurry from Binance, open interest from Delta; and can old options still be read?
c = Crypto()
for k in ("BTC", "ETH"):
    t, end, got = int(datetime(2026, 10, 25).timestamp()) * 1000, int(time.time()) * 1000, []
    while t < end:
        r = c._klines(k, f"&limit=1000&startTime={t}")
        if not r: break
        got += [[int(x.t), x.o, x.h, x.l, x.c, x.v, x.buy] for x in r]; t = int(r[-1].t * 1000) + 60_000; time.sleep(.05)
    oi, t = {}, int(datetime(2026, 10, 25).timestamp())
    while t < time.time():
        for x in get(f"{DELTA}/v2/history/candles?resolution=1m&symbol=OI:{k}USD&start={t}&end={t + 1900 * 60}").get("result") or []: oi[int(x["time"])] = number(x["close"])
        t += 1900 * 60
    print(write(f"C_{k}", [[*r, oi.get(r[0], "")] for r in got]), "with oi", len(oi), flush=True)
for s in ("C-BTC-49000-301226", "MARK:C-BTC-49000-301226", "C-BTC-50000-311226", "C-BTC-49600-010127", "MARK:C-BTC-49600-010127"):
    r = get(f"{DELTA}/v2/history/candles?resolution=1m&symbol={s}&start={int(datetime(2026, 12, 29, 12).timestamp())}&end={int(datetime(2026, 12, 30, 12).timestamp())}").get("result") or []
    print("delta", s, len(r), r[:1])
print("bad", len(bad), bad[:12])
