"""More options with open interest for a clean exam: three more indices, thirty stocks, four commodities, and Bitcoin and Ether day by day."""
import csv, gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, date, timezone
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from league.data import LISTS, UPSTOX, DELTA, GOODS, fetch, number
from league.clock import IST
out = Path("more"); out.mkdir(); today = date(2027, 1, 1); lock, last, bad = Lock(), [0.0], []
def get(url, tries=3):
    for i in range(tries):
        with lock: time.sleep(max(0, last[0] + 0.15 - time.time())); last[0] = time.time()
        try: return json.loads(fetch(url))
        except Exception as e: err = f"{type(e).__name__} {str(e)[:80]}"; time.sleep(2 * i + 1)
    bad.append((url[-90:], err)); return {}
def months(a, b):
    while a <= b:
        n = (a.replace(day=1) + timedelta(days=32)).replace(day=1); yield a, min(b, n - timedelta(days=1)); a = n
def candles(key, a):
    k, got = quote(key, safe=""), {}
    for x, y in months(a, today):
        for c in (get(f"{UPSTOX}/v3/historical-candle/{k}/minutes/1/{y}/{x}").get("data") or {}).get("candles") or []: got[int(datetime.fromisoformat(c[0]).timestamp())] = c
    return [[t, *got[t][1:7]] for t in sorted(got)]
def write(name, rows):
    if rows:
        with gzip.open(out / f"{name}.csv.gz", "wt") as f: csv.writer(f).writerows(rows)
    return f"{name} {len(rows)}"
L = {x: json.loads(gzip.decompress(fetch(LISTS.format(x), None, 4, 60))) for x in ("NSE", "BSE", "MCX")}
E = lambda r: datetime.fromtimestamp(r["expiry"] / 1000, IST).date()
fo = [r for x in ("NSE", "BSE", "MCX") for r in L[x] if r.get("segment") in ("NSE_FO", "BSE_FO", "MCX_FO")]
spot, jobs = {}, []
for r in fo: spot.setdefault(r["underlying_symbol"], r["underlying_key"])
def near(u, n, a, key=None, fam=None):
    rs = [r for r in fo if r["underlying_symbol"] == (fam or u) and r["instrument_type"] in ("CE", "PE") and E(r) >= date(2027, 1, 12)]
    ends = sorted({E(r) for r in rs}); m = next((x for x in ends if x >= date(2027, 1, 24)), ends[-1]) if u not in GOODS else ends[0]
    rs = [r for r in rs if E(r) == m]; c = candles(key or spot[u], date(2026, 12, 31)); p = c[-1][4]
    ks = sorted({r["strike_price"] for r in rs}); step = {"SENSEX": 500, "FINNIFTY": 100, "MIDCPNIFTY": 100}.get(u)
    if step: ks = [k for k in ks if k % step == 0]
    ks = set(sorted(ks, key=lambda k: abs(k - p))[:n]); print(u, m, p, sorted(ks)[:1], sorted(ks)[-1:], rs[0].get("lot_size"), flush=True)
    for r in rs:
        if r["strike_price"] in ks: jobs.append((f"O_{u}_2027-01-25_{r['strike_price']:g}_{r['instrument_type']}", r["instrument_key"], a))
for u in ("SENSEX", "FINNIFTY", "MIDCPNIFTY"): near(u, 13, date(2026, 11, 9))
for u in "BHARTIARTL BAJFINANCE MARUTI M&M TATASTEEL HINDALCO JSWSTEEL SUNPHARMA ADANIENT TITAN BEL TRENT SHRIRAMFIN JIOFIN INDUSINDBK ADANIPORTS COALINDIA ONGC EICHERMOT BAJAJFINSV".split():
    if u in spot: near(u, 8, date(2026, 11, 16))
for u in GOODS:
    f = min((r for r in fo if r["underlying_symbol"] == u and r["instrument_type"] == "FUT"), key=E); near(u, 11, date(2026, 12, 1), f["instrument_key"])
print(len(jobs), "jobs", flush=True)
with ThreadPoolExecutor(6) as p: r = list(p.map(lambda j: write(j[0], candles(*j[1:])), jobs))
print(" | ".join(r[::12]), flush=True)
# Delta: for every day the options of the next evening close to the price
def delta(sym, a, b): return get(f"{DELTA}/v2/history/candles?resolution=1m&symbol={sym}&start={a}&end={b}", 2).get("result") or []
x = delta("OI:C-BTC-50000-311226", int(datetime(2026, 12, 30, 12, tzinfo=timezone.utc).timestamp()), int(datetime(2026, 12, 31, 12, tzinfo=timezone.utc).timestamp())); print("option oi", len(x), x[:1], x[-1:])
def one(j):
    u, k, y, d = j; s = f"{y}-{u}-{k}-{d:%d%m%y}"; b = int(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp()); a = b - 30 * 3600
    m = {int(z["time"]): z for z in delta("MARK:" + s, a, b)}
    if not m: return 0
    oi = {int(z["time"]): number(z["close"]) for z in delta("OI:" + s, a, b)}
    write("D_" + s.replace("-", "_"), [[t, m[t]["open"], m[t]["high"], m[t]["low"], m[t]["close"], 0, oi.get(t, "")] for t in sorted(m)]); return 1
js = []
for u, st in (("BTC", 200), ("ETH", 10)):
    day = {int(z["time"]): z["close"] for a in range(0, 46, 1) for z in get(f"{DELTA}/v2/history/candles?resolution=1h&symbol={u}USD&start={int(datetime(2026, 11, 16, 12, tzinfo=timezone.utc).timestamp()) + a * 86400}&end={int(datetime(2026, 11, 16, 12, tzinfo=timezone.utc).timestamp()) + a * 86400 + 3600}").get("result") or []}
    for a in range(46):
        d = date(2026, 11, 17) + timedelta(days=a); p = day.get(int(datetime(2026, 11, 16, 12, tzinfo=timezone.utc).timestamp()) + a * 86400)
        if p:
            g = 400 if u == "BTC" else 20
            for i in range(-3, 4):
                for y in "CP": js.append((u, int(round(p / g) * g + i * g), y, d))
with ThreadPoolExecutor(6) as p: n = sum(p.map(one, js))
print("delta", len(js), n, "bad", len(bad), bad[:5])
