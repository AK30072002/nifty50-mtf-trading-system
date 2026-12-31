"""Old one-minute candles of the four commodities, Bitcoin and Ethereum, to check which strategies suit which market. Public prices, no token."""
import csv, gzip, json, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from league.data import India, Crypto, GOODS, LISTS, UPSTOX, fetch, number
from league.clock import IST
from urllib.parse import quote
out = Path("hist"); out.mkdir()
def write(name, rows):
    with gzip.open(out / f"{name}.csv.gz", "wt") as f:
        w = csv.writer(f)
        for r in rows: w.writerow(r)
    print(name, len(rows), rows and datetime.fromtimestamp(rows[0][0], IST), rows and datetime.fromtimestamp(rows[-1][0], IST), flush=True)
rows = [r for r in json.loads(gzip.decompress(fetch(LISTS.format("MCX"), None, 4, 60))) if r.get("instrument_type") == "FUT" and r["underlying_symbol"] in (*GOODS, "GOLD", "SILVER")]
today = datetime.now(IST).date()
for u in (*GOODS, "GOLD", "SILVER"):
    for i, r in enumerate(sorted((r for r in rows if r["underlying_symbol"] == u), key=lambda r: r["expiry"])[:3]):
        got = {}
        for a in range(0, 150, 25):
            try:
                x = json.loads(fetch(f"{UPSTOX}/v3/historical-candle/{quote(r['instrument_key'], safe='')}/minutes/1/{today - timedelta(days=a + 1)}/{today - timedelta(days=a + 25)}"))
                got |= {int(datetime.fromisoformat(c[0]).timestamp()): c for c in (x.get("data") or {}).get("candles") or []}
            except Exception as e: print(u, i, a, type(e).__name__, e)
            time.sleep(.3)
        write(f"{u}_{i}", [[t, *got[t][1:7]] for t in sorted(got)])
c = Crypto()
for a, b in (("2024-10-20", "2024-12-20"), ("2025-07-20", "2025-09-20"), ("2026-04-01", "2026-06-01"), ("2026-10-25", "2026-12-28")):
    for k in ("BTC", "ETH"):
        t, end, got = int(datetime.fromisoformat(a).timestamp()) * 1000, int(datetime.fromisoformat(b).timestamp()) * 1000, []
        while t < end:
            r = c._klines(k, f"&limit=1000&startTime={t}")
            if not r: break
            got += [[int(x.t), x.o, x.h, x.l, x.c, x.v, x.buy] for x in r if x.t * 1000 < end]
            t = int(r[-1].t * 1000) + 60_000
            time.sleep(.05)
        write(f"{k}_{a}", got)
