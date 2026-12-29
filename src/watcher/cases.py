"""Every signal and every trade as one case: why the system took this side, what spoke against it at that second, what happened then."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from n50.market.clock import ist_date
from n50.research.scoreboard import typical_cost
from n50.signals.steps import REASONS

from .archive import Breadth, Orders
from .busy import Busy, vix_at
from .chart import Chart, pattern, shape
from .names import BASE, HOLD, NIFTY, STEPS, close_of, far, price

LATER = 4 * 3600.0                             # so long the price is watched after the end
H = 3600.0

# What each warning means. All limits were fixed on 28 December, before the first trade, and stay as they are until the weekly report.
WARN = {
    "move4h": "Against the move of the last 4 hours", "move1h": "Against the move of the last hour", "orders": "More orders on the other side in the last 15 minutes",
    "stocks": "Most of the 50 stocks went the other way in the last 15 minutes", "candle": "The 15-minute candle pointed the other way", "late": "Late: price had already run this way for half an hour", "place": "Bought near the top or sold near the bottom of the last 6 hours",
    "average": "On the wrong side of the day's average price", "tight": "Stop closer than a normal 15-minute candle", "far": "Target further than price normally goes in that time",
    "way": "A turning point of the 4-hour chart in the way", "weak": "Only reason: the last candle's low or high was taken out", "sideways": "The system itself saw no trend",
    "quiet": "Quiet market", "again": "The same side had just lost", "costs": "Costs were a quarter of the stop or more", "news": "A headline in the hour before pointed the other way", "event": "A planned number or speech within an hour",
    "shelf": "A price where much was traded yesterday just ahead",            # this one from 29 December, also before the first trade
}
END = {
    "right": "Right: target reached", "gain": "Closed with a gain before the target", "wrong": "Wrong direction", "shaken": "Right direction, but stopped out first",
    "turned": "In profit, then turned round", "nothing": "Too little movement, time ran out", "costs": "Right before costs, a loss after costs", "early": "Closed because the trend changed",
    "open": "Still open", "wait": "Lost; the cause is decided four hours after the end",
}
SEEN = [       # what the texts of the system mean; {a} is low or high, {b} those who were caught, {c} what they did
    (r"sweep of the last", "price went past the last candle's {a} and came back, so the stop-losses there were taken out"),
    (r"did not move price", "a lot was {c} and price still did not go {d}, so those traders are stuck"),
    (r"waiting order held", "a large waiting order took everything and did not give way"),
    (r"left its range", "price left its range and stayed outside"),
    (r"return to the broken (\S+) (\w+)", "price came back to a {0} {1} that it had broken before"),
    (r"back in its (.+)", "price came back into its {0} (level)"),
    (r"pullback to its average", "price had come back to its average (chart pattern)"),
    (r"holds at (.+)", "price held at {0} (level)"),
    (r"left a zone of large orders", "price left a zone where large orders had traded"),
    (r"nine candles", "nine candles in one direction, so the move looked tired (chart pattern)"),
    (r"ran ([\d.]+) ranges ahead", "price had run {0} candle lengths away from its average, so a small trade back to it"),
]


@dataclass(slots=True)
class Case:
    market: str
    setup: str
    side: int
    ts: float
    price: float
    stop: float                                # distances
    target: float
    until: float
    cost: float
    why: str = ""
    refused: str = ""
    end: float = 0.0
    move: float = 0.0
    flip: float | None = None                  # what the opposite trade made, after costs, in stop distances
    trade: dict | None = None                  # the paper trade, if there was one
    warn: dict[str, str] = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    result: str = "open"
    told: str = ""

    @property
    def account(self) -> bool:
        return bool(self.trade and self.trade["counts"])

    @property
    def base(self) -> bool:
        return self.setup in BASE

    @property
    def key(self) -> str:
        return f"{self.market}-{int(self.ts)}-{self.setup}"

    @property
    def r(self) -> float:
        """Result after costs for each unit lost at the stop."""
        return (self.move - self.cost) / (self.stop + self.cost) if self.end else 0.0


def reasons(why: str, side: int) -> list[str]:
    """The system's own reason, said in full."""
    w = dict(a="low" if side > 0 else "high", c="sold" if side > 0 else "bought", d="down" if side > 0 else "up")
    out = []
    for part in re.split(r"[;,] ", why):
        for rx, say in SEEN:
            m = re.search(rx, part)
            if m:
                tf = re.match(r"(?:15m: )?(\d+m) ", part)
                s = say.format(*m.groups(), **w)
                s = f"{tf[1]}: {s}" if tf else s
                if s not in out:
                    out.append(s)
                break
    return out


FIRST = {     # which warning explains an ending best, the strongest first
    "wrong": "move4h candle move1h stocks orders weak sideways late event way place average again quiet tight shelf far news", "wait": "move4h candle move1h stocks orders weak sideways late event way place average again quiet tight shelf far news",
    "shaken": "tight event late place quiet move1h candle stocks orders weak news", "turned": "way shelf far event move4h late place orders candle sideways weak quiet tight news",
    "nothing": "quiet far sideways weak way shelf", "costs": "costs far quiet way sideways", "early": "move4h sideways move1h stocks orders candle weak late way",
}


def cause(c: Case) -> list[str]:
    """The one or two warnings that fit the ending best. Likely, not proven: the table of all signals has to confirm it."""
    return [w for w in FIRST.get(c.result, "").split() if w in c.warn][:2]


def label(why: str) -> str:
    """What the system thought of the big picture."""
    m = re.match(r"(1h \w+, 4h \w+(?:, but the last day of trading went nowhere)?)", why)
    return m[1] if m else ""


def collect(a: dict, charts: dict[str, Chart], now: float) -> list[Case]:
    """Signals from the journal. The same setup of the same side within half an hour counts once, unless it was traded."""
    found: dict[tuple, dict] = {}
    opened, closed = {}, {}
    for e in a["events"]:
        if e["kind"] == "close":
            closed[(e["id"], e["entry_ts"])] = e
            continue
        k = (e["symbol"], e["strategy"], 1 if e["side"] == "LONG" else -1, e["created"])
        x = found.setdefault(k, dict(first=e, refused=""))
        if e["kind"] == "skip":
            x["refused"] = e["why"]
        elif e["kind"] == "open":
            opened[k], x["refused"] = e, ""
    out, last = [], {}
    for k, x in sorted(found.items(), key=lambda q: q[1]["first"]["ts"]):
        symbol, setup, side, created = k
        e, o, ch = opened.get(k) or x["first"], opened.get(k), charts.get(symbol)
        if ch is None or not len(ch.t):
            continue
        if o is None and created - last.get(k[:3], -1e9) < 1800:
            continue
        ts, entry = float(o["entry_ts"] if o else max(created, x["first"]["ts"])), float(o["entry_spot"] if o else e["entry"])
        stop, target = side * (entry - e["stop"]), side * (e["target"] - entry)
        if stop <= 0 or target <= 0:
            continue
        p = ch.ago(ts, 0)
        if o is None and p is not None and abs(p - entry) > 0.15 * stop:                    # an order that waits for a better price
            q = ch.between(ts, ts + 3600)
            hit = [t for t, h, l in zip(ch.t[q], ch.h[q], ch.l[q]) if l <= entry <= h]  # noqa: E741
            if not hit:
                continue
            ts = float(hit[0]) + 30
        last[k[:3]] = created
        c = Case(symbol, setup, side, ts, entry, stop, target, min(ts + HOLD.get(setup, 1e9), close_of(ts) - 600), typical_cost(symbol, entry), "; ".join(e["reasons"]), x["refused"])
        if o:
            t = closed.get((o["id"], o["entry_ts"]))
            c.until = o["exit_by"]
            c.trade = dict(counts=not o["paper_only"], entry_ts=ts, entry_spot=entry, symbol=o["contract"], lots=o["lots"], risk=o["planned_loss"], premium_in=o["premium_in"], note="a small trial trade" if o["plan"].get("trial") else "",
                           exit_ts=0.0, exit_spot=0.0, net=0.0, gross=0.0, costs=0.0, reason="", best=0.0)
            if t:
                c.trade |= dict(exit_ts=t["exit_ts"], exit_spot=t["exit_spot"], net=t["net"], gross=t["net"] + t["costs"], costs=t["costs"], reason=t["reason"], best=t["best"] * stop, premium_out=t["premium_out"])
        what, at, move = ch.touch(ts, min(now, c.until), side, entry, stop, target)
        if what != "time" or now >= c.until:
            c.end, c.move = at, move
        if c.trade and c.trade["exit_ts"]:
            c.end, c.move = c.trade["exit_ts"], side * (c.trade["exit_spot"] - entry)
        out.append(c)
    return sorted(out, key=lambda c: c.ts)


_num = far


def look(c: Case, ch: Chart, od: Orders, news: list[dict], br: Breadth | None = None, busy: Busy | None = None, vix: list | None = None) -> None:
    """What could be seen at the second of the signal. Nothing later is used here."""
    s, t, p, f = c.side, c.ts, c.price, c.facts
    way, other = ("up", "fallen") if s > 0 else ("down", "risen")
    did = "bought" if s > 0 else "sold"
    f["moved"] = {k: ch.moved(t, p, n) for k, n in (("15m", 15), ("30m", 30), ("1h", 60), ("4h", 240), ("24h", 1440))}
    bars = {k: ch.frame(k, t, p) for k in ("5m", "15m", "1h", "4h")}
    size = {k: sum(b.size for b in x[-15:-1]) / max(1, len(x[-15:-1])) for k, x in bars.items()}
    f["candles"] = {k: (shape(x[-1], size[k]), pattern(x), "".join("▲" if b.side > 0 else "▼" if b.side < 0 else "–" for b in x[-4:-1])) for k, x in bars.items() if len(x) > 3}
    f["orders"] = {n: od.share(t, n) for n in (1, 5, 15, 60)}
    f["who"] = od.snaps.get(str(t), {}).get("who", {})
    six = ch.between(t - 6 * H, t - 60)
    lo, hi = (float(ch.l[six].min()), float(ch.h[six].max())) if six.stop > six.start else (p, p)
    f["place"] = (p - lo) / (hi - lo) if hi > lo else 0.5
    f["range"] = (lo, hi)
    f["average"] = od.average(t)

    for k, n, name in (("move4h", "4h", "4 hours"), ("move1h", "1h", "hour")):
        m, z = f["moved"][n]
        if s * z <= -1:
            c.warn[k] = f"price had {other} {_num(m, c.market)} in the last {name}, {abs(z):.1f} times the usual move"
    o = f["orders"][15]
    if o is not None and s * o <= -0.05:
        c.warn["orders"] = f"by an estimate from volume, {abs(o):.0%} more was {'sold' if s > 0 else 'bought'} than {did} in the last 15 minutes"
    f["stocks"] = up = br.up(t) if br and c.market == NIFTY else None
    if up is not None and (up if s > 0 else 1 - up) < 0.4:
        c.warn["stocks"] = f"{1 - up if s > 0 else up:.0%} of NIFTY by weight had {'fallen' if s > 0 else 'risen'}"
    b = bars["15m"]
    b = b[-2] if len(b) > 1 and t - b[-1].start < 180 else b[-1]
    if b.side == -s and b.body >= 0.5:
        c.warn["candle"] = f"the 15-minute candle was {'red' if s > 0 else 'green'} with a body of {b.body:.0%}"
    m, z = f["moved"]["30m"]
    if s * z >= 1.5:
        c.warn["late"] = f"price had already gone {way} {_num(m, c.market)} in 30 minutes, {abs(z):.1f} times the usual move"
    at = f["place"] if s > 0 else 1 - f["place"]
    if at >= 0.75:
        c.warn["place"] = f"it {did} at {min(f['place'], 1):.0%} of the last 6 hours' range (0% is the low, 100% the high)" if 0 <= f["place"] <= 1 else f"it {did} beyond the {'high' if s > 0 else 'low'} of the last 6 hours"
    if f["average"] and s * (p - f["average"]) < -0.25 * size["15m"]:
        c.warn["average"] = f"price was {'below' if s > 0 else 'above'} the day's average of {price(f['average'])}"
    if size["15m"] and c.stop < 0.8 * size["15m"]:
        c.warn["tight"] = f"the stop was {_num(c.stop, c.market)} away, a usual 15-minute candle is {_num(size['15m'], c.market)}"
    hold = max(min(c.until - t, 24 * H), 0) / 60                 # a signal after 3:20 PM has no time left
    go = ch.usual(t, hold) * p
    if go and c.target > go:
        c.warn["far"] = f"the target was {_num(c.target, c.market)} away, price usually moves {_num(go, c.market)} in {hold / 60:.1f} hours"
    way_ = sorted((s * (x - p), x, n) for x, n in ch.turns(t, p) if n.startswith("4h") and 0.15 * c.stop < s * (x - p) < 0.5 * c.target)
    if way_:
        d, x, n = way_[0]
        c.warn["way"] = f"a {n} at {price(x)}, only {_num(d, c.market)} ahead"
    f["vix"], f["busy"] = vix_at(vix or [], t), busy.look(t, p, s, c.stop, c.target) if busy else {}
    x = f["busy"].get("ahead")
    if x:
        c.warn["shelf"] = f"{price(x[0])} to {price(x[1])}, {_num(s * ((x[0] if s > 0 else x[1]) - p), c.market)} ahead"
    if c.setup in STEPS:
        why = [r for r in REASONS if r in c.why]
        if c.why and why == ["sweep of the last"]:
            c.warn["weak"] = "no other clear reason was there. In a moving market almost every candle takes out the last one"
        x = label(c.why)
        if "1h sideways" in x or "nowhere" in x or ("1h up" in x and "4h down" in x) or ("1h down" in x and "4h up" in x):
            c.warn["sideways"] = f"its own view was: {x}"
    n = ch.end(t)
    if n > 300:
        h, l = ch.h[max(0, n - 1440):n], ch.l[max(0, n - 1440):n]  # noqa: E741
        q = [float(h[i:i + 60].max() - l[i:i + 60].min()) for i in range(0, len(h) - 59, 60)]
        last, mean = float(h[-60:].max() - l[-60:].min()), sum(q) / len(q)
        f["hour"] = (last, mean)
        if last < 0.6 * mean:
            c.warn["quiet"] = f"price moved only {_num(last, c.market)} in the last hour, usually {_num(mean, c.market)}"
    if c.stop and c.cost / c.stop >= 0.25:
        c.warn["costs"] = f"costs of {_num(c.cost, c.market)} against a stop of {_num(c.stop, c.market)}"
    for x in news:
        if c.market in x["markets"] and t - H <= x["ts"] <= (t + H if x["planned"] else t) and (x["planned"] or x["tone"].get(c.market, 0) == -s):
            c.warn["event" if x["planned"] else "news"] = x["title"] if x["planned"] else f"{x['source']}: {x['title']}"      # the latest one


def judge(c: Case, ch: Chart, now: float) -> None:
    """How it ended, and what price did in the four hours after it."""
    t = c.trade if c.account else None
    if t and not t["exit_ts"] or not t and not c.end:
        return
    end = t["exit_ts"] if t else c.end
    s, k = c.side, c.market
    best, worst = ch.reach(c.ts + 60, end, s, c.price)
    if t:
        best = max(best, t["best"])
    f = c.facts
    f["best"], f["worst"] = best, worst
    seen = min(now, max(end, min(end + LATER, close_of(end))))
    known = now >= min(end + LATER, close_of(end) + 60)
    good, bad = ch.reach(end + 60, seen, s, c.price) if seen > end + 60 else (0.0, 0.0)
    f["after"] = (good, bad, (seen - end) / H)
    net = t["net"] if t else c.r
    hit = t["reason"] if t else "stop-loss" if c.move <= -c.stop else "target" if c.move >= c.target else "time is up"
    if hit == "target" and net > 0:
        c.result = "right"
        c.told = f"Price reached the target {_num(c.target, k)} away."
    elif net > 0:
        c.result, c.told = "gain", "It was closed with a gain before the target."
    elif t and hit not in ("stop-loss", "target", "time is up"):
        go = ch.touch(end, seen, s, c.price, c.stop, c.target)
        c.result = "early"
        c.told = f"Closed because {hit}." + (f" At its best it was {_num(best, k)} in profit." if best > 0 else "") + {
            "target": f" Had it stayed, it would have reached the target {(go[1] - end) / 60:.0f} minutes later. The direction was right.", "stop": " Had it stayed, it would have hit the stop."}.get(go[0], "")
    elif (t and t["gross"] > 0) or (not t and c.move > 0):
        c.result, c.told = "costs", "Price went the right way, but not far enough to pay the costs."
    elif hit == "stop-loss":
        back = ch.touch(end, seen, s, c.price, 2 * c.stop, c.target)
        if back[0] == "target":
            c.result = "shaken"
            c.told = f"After the stop, price turned and reached the target anyway, {(back[1] - end) / 60:.0f} minutes later. The direction was right, the stop was hit first."
        elif best >= c.stop or best >= 0.5 * c.target:
            c.result, c.told = "turned", f"It was {_num(best, k)} in profit at its best, then price turned round and hit the stop {_num(c.stop, k)} away."
        elif known or back[0] == "stop":
            c.result = "wrong"
            c.told = f"Price went at most {_num(best, k)} the right way. After the stop it went on, up to {_num(bad, k)} against the trade." if bad > 1.2 * c.stop else \
                f"Price went at most {_num(best, k)} the right way, then to the stop. After that it stayed near the stop."
        else:
            c.result, c.told = "wait", f"Price went at most {_num(best, k)} the right way, then to the stop."
    else:
        c.result, c.told = "nothing", f"In the time allowed, price went at most {_num(best, k)} the right way and {_num(worst, k)} the wrong way."
    if c.flip is None:
        w, at, m = ch.touch(c.ts, min(now, c.until), -s, c.price, c.stop, c.target)
        if w != "time" or now >= c.until:
            c.flip = (m - c.cost) / (c.stop + c.cost)


def build(a: dict, news: list[dict], now: float) -> tuple[list[Case], dict[str, Chart], dict[str, Orders]]:
    charts = {k: Chart(v) for k, v in a["candles"].items() if v}
    orders, br = {k: Orders(a["candles"], k) for k in {NIFTY} | {e["symbol"] for e in a["events"] if e.get("symbol")}}, Breadth(a["candles"])
    busy = {k: Busy(a["candles"], k) for k in orders}
    cs = collect(a, charts, now)
    for c in cs:
        look(c, charts[c.market], orders[c.market], news, br, busy[c.market], a.get("vix"))
        judge(c, charts[c.market], now)
    for i, c in enumerate(cs):                                    # known at that second: which trades of this side had already lost today
        for q in reversed(cs[:i]):
            end = q.trade["exit_ts"] if q.account else q.end
            if q.market == c.market and q.side == c.side and (q.account if c.base else q.setup == c.setup) and end and end <= c.ts and ist_date(end) == ist_date(c.ts):
                if (q.trade["net"] if q.account else q.r) < 0:
                    c.warn["again"] = f"the last {'buy' if c.side > 0 else 'sell'} trade had lost {(c.ts - end) / 60:.0f} minutes before"
                break
    return cs, charts, orders
