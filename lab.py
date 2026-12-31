"""Which candles and which ideas suit commodities and crypto? The whole program on old prices, with calculated option prices. lab.py CRYPTO|MCX FROM TO"""
import sys, json, time, csv, gzip, collections
sys.path[:0] = ["src", "tests"]
from pathlib import Path
from datetime import datetime
import numpy as np
from league import engine, accounts
from league.accounts import OWN, MODEL, POOL
from league.clock import IST, ist, is_open
from league.market import Bar
from league.options import Contract, Quote, price
from league.engine import Engine, TASTE, Taste
from league.strategies import RULES
kind, A, B = sys.argv[1], sys.argv[2], sys.argv[3]
pool = "crypto" if kind == "crypto" else "commodity"
L = json.load(open("lists.json"))[A]
NEW21 = frozenset(k for k, r in RULES.items() if r.look.__module__ == "league.patterns")
Q = json.load(open("lists.json"))
b, c = frozenset(Q["b " + A]), frozenset(Q["c " + A])
if pool == "crypto":
    VAR = {"now": Taste((0, 2), .10, frozenset(L[:20])), "best of 100": Taste((0, 2), .10, b), "now and new": Taste((0, 2), .10, c), "all 100": Taste((0, 2), .10)}
else:
    VAR = {"now": Taste((0, 2), .10, frozenset(L[:-15]), True), "best of 100": Taste((0, 2), .10, b, True), "now and new": Taste((0, 2), .10, c, True), "all 100": Taste((0, 2), .10, None, True)}
OWN.clear(); TASTE.clear()
for k, v in VAR.items(): OWN[f"model {k}"] = pool; TASTE[f"model {k}"] = v
engine.MODELS = (MODEL, *OWN)
import league.engine as E_
SET = {"BTC": (.52, 200, .001, .016, 85), "ETH": (.55, 10, .01, .018, 85), "GOLDM": (.215, 1000, 10, .005, 1), "SILVERM": (.37, 1000, 5, .005, 1), "CRUDEOIL": (.40, 50, 10, .003, 1), "NATURALGAS": (.76, 5, 250, .0065, 1)}   # volatility, strikes, lot, gap, rupees
keys = ("BTC", "ETH") if pool == "crypto" else ("GOLDM", "SILVERM", "CRUDEOIL", "NATURALGAS")
g = "crypto" if pool == "crypto" else "mcx"
a, b = (datetime.fromisoformat(x).replace(tzinfo=IST).timestamp() for x in (A, B))
def load(k):
    out = []
    for f in sorted(Path("hist").glob(f"{k}_*.csv.gz")):
        if g == "mcx" and not f.name.startswith(f"{k}_0"): continue
        for r in csv.reader(gzip.open(f, "rt")):
            t = float(r[0])
            if a <= t < b and is_open(g, t):
                r = [float(x) for x in r]
                out.append(Bar(t, *r[1:6], r[6] if g == "crypto" else r[5] / 2, 1e6 if g == "crypto" else r[6]))
    return out
class Sim:
    price, now = {}, 0.0
    def contracts(self, key, side, spot, minutes, now):
        v, s, lot, gap, rs = SET[key]
        if g == "crypto":
            e = (now + minutes * 60 + 3 * 3600 - 43200) // 86400 * 86400 + 86400 + 43200
            ends = [e, e + 86400, e + 2 * 86400]
        else: ends = [now // 86400 * 86400 + 22 * 86400 + 63000]
        mid = round(spot / s) * s
        return [Contract(f"{key}|{mid + i * s * side:g}|{'C' if side > 0 else 'P'}|{x:.0f}", f"{key} {mid + i * s * side:g} {'CE' if side > 0 else 'PE'}", side > 0, mid + i * s * side, x, "delta" if g == "crypto" else "mcx", lot * rs, 1.0, lot) for x in ends for i in range(-2, 6)]
    def quotes(self, cs):
        out = {}
        for c in cs:
            k = c.key.split("|")[0]; v, s, lot, gap, rs = SET[k]
            p = price(self.price[k], c.strike, (c.expiry - self.now) / (365 * 86400), v, c.call); h = max(1e-3, p * gap / 2)
            out[c.key] = Quote(self.now, [(max(1e-3, p - h), 5000.0)] if p > 1e-2 else [], [(p + h, 5000.0)], p, 1000.0)
        return out
sim, bars = Sim(), {k: load(k) for k in keys}
print("bars", {k: len(v) for k, v in bars.items()}, flush=True)
warm = a + 8 * 86400 if g == "crypto" else a + 11 * 86400
e = Engine(lambda: sim.now); sim.now = warm
for k in keys:
    h = [x for x in bars[k] if x.t < warm]; sim.price[k] = h[-1].c; e.add(sim, k, g, k, h)
by = collections.defaultdict(dict)
for k in keys:
    for x in bars[k]:
        if x.t >= warm: by[x.t][k] = x
cur, t0, S, T, days = None, time.time(), collections.defaultdict(lambda: [0, 0., 0., 0., 0, 0]), collections.defaultdict(list), []
def close(t):
    side = {"call": [], "put": []}
    for f in e.finished:
        w = e.ways.get(f.id)
        if not w or RULES[f.rule].control: continue
        c = f.points / f.stop
        for name in (f"speed {f.speed}", f"cost {'<.1' if c < .1 else '<.2' if c < .2 else '<.4' if c < .4 else '>.4'}", f"side {f.side}", f"mates {min(len(f.mates), 3)}", f"{f.market} speed {f.speed}", f"cheap speed {f.speed}" if c < .2 else "dear", f"hour {ist(f.ts).hour // 3 * 3}", f"trend {int(np.sign(f.x[1]))}", f"IDEA {f.rule} {f.speed} {'cheap' if c < .1 else 'mid' if c < .2 else 'dear'}", f"CELL {'<.1' if c < .1 else '<.2' if c < .2 else '>.2'} trend {int(np.sign(f.x[1]))} mates {min(len(f.mates), 3)}", *([f"LIST {'<.1' if c < .1 else '<.2'} speed {f.speed}"] if c < .2 and f.rule in L[:20] else [])):
            z = S[name]; z[0] += 1; z[1] += w.get("plain", 0); z[2] += w.get("quick", 0); z[3] += w.get("run", 0); z[4] += w.get("plain", 0) > 0; z[5] += w.get("plain", 0) ** 2
    for x in e.trades:
        if x.who in engine.MODELS or x.who == "coin": T[x.who].append((round(x.net), round(x.net / x.risk, 2)))
    line = e.end_day(); days.append(line); e.new_day(t)
for t in sorted(by):
    d = ist(t).date()
    if cur is None: e.day = d
    elif d != cur: close(t)
    cur = d
    for i in range(4):
        got = {}
        for k, x in by[t].items():
            up = abs(x.h - x.o) < abs(x.o - x.l); path = [x.o, x.h if up else x.l, x.l if up else x.h, x.c]; seen = path[:i + 1]
            sim.price[k] = path[i]; got[k] = dict(bars=[Bar(x.t, x.o, max(seen), min(seen), path[i], x.v * (i + 1) / 4, x.buy * (i + 1) / 4, x.oi)], book=0.0)
        sim.now = t + 14 * i + 5; e.step(sim.now, got)
    if "--quick" in sys.argv and time.time() - t0 > 60: break
close(sim.now)
print("time", round(time.time() - t0), "days", len(days), "errors", dict(e.errors), e.last_error)
print("costs in % of price", {k: round(v * 100, 4) for k, v in e.points.items()})
for who, x in sorted(T.items()):
    n = [v for v, _ in x]; cum = np.cumsum(n); print("ACCOUNT", who, "trades", len(n), "won", f"{np.mean([v > 0 for v in n]):.0%}", "net", sum(n), "avg", round(float(np.mean([r for _, r in x])), 3), "low", round(float(min(cum.min(), 0))))
for who in engine.MODELS:
    if who not in T: print("ACCOUNT", who, "no trades")
ideas = [x for (k, p), x in e.accounts.items() if p == pool and k in RULES and k != "coin"]
print("IDEAS net", round(sum(x.done for x in ideas)), "trades", sum(x.trades for x in ideas), "ahead", sum(x.done > 0 for x in ideas))
for k, z in sorted(S.items()): print("SIG", json.dumps([k, z[0], *(round(v, 3) for v in z[1:])]))
f = [[k.split("|")[1], round(p.done), p.trades, p.won, round(p.r, 2), round(p.rr, 2)] for k, p in e.combos.every("form", pool) if p.trades]
for i in range(0, len(f), 40): print("FORM", json.dumps(f[i:i + 40], separators=(",", ":")))
