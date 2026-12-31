import time, collections
from league.data import Crypto
from league.options import choose
c, now = Crypto(), time.time(); c.load(now)
for k in ("BTC", "ETH"):
    b = c._klines(k, "&limit=60"); spot = b[-1].c; stop = spot * .004
    for side in (1, -1):
        cs = c.contracts(k, side, spot, 180, now); t = time.time(); q = c.quotes(cs); took = time.time() - t
        first = {x.key: x for _, x in [(y.key, z) for y, z in c.chain(k)]} if 0 else {y.key: z for y, z in c.chain(k)}
        rows = [(x, q[x.key]) for x in cs if x.key in q]; thin = [(x, first[x.key]) for x, _ in rows]
        one = sum(z.asks[0][1] <= 5 for _, z in thin if z.asks)
        a, d = (choose("crypto", r, spot, side, stop, 2 * stop, 180, time.time(), 50000, 2500) for r in (thin, rows))
        say = lambda x: x if isinstance(x, str) else f"{x.contract.name if hasattr(x.contract,'name') else x.contract.key} {x.lots} lots, planned loss {x.loss:.0f}"
        print(k, "call" if side > 0 else "put", f"{spot:g}", len(cs), "options,", one, "of them with at most 5 lots from the best seller;", f"{took:.1f} s; list only: {say(a)} | whole book: {say(d)}")
        for x, z in sorted(rows, key=lambda r: abs(r[0].strike - spot))[:3]: print("   ", x.key, "list", first[x.key].asks, "book", z.asks[:4], "lots within 3%", sum(n for p, n in z.asks if p <= z.ask * 1.03))
