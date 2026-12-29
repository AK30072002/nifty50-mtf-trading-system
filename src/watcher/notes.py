"""The notes themselves, as pages that GitHub shows directly."""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from pathlib import Path

import numpy as np

from n50.market.clock import ist_date

from . import follow, moves
from .archive import Orders
from .busy import BANDS, SPOT, band
from .cases import END, WARN, Case, cause, reasons
from .chart import Chart
from .draw import picture
from .names import NIFTY, SETUPS, close_of, far, full as named, group, ist, price, rs
from .news import everything, reaction

BUY = {1: "Buy", -1: "Sell"}
SURE = 20                                    # fewer independent moments than this on either side say nothing


def day(ts: float) -> str:
    return ist(ts, "%Y-%m-%d")


def page_of(c: Case) -> str:
    return f"notes/{day(c.ts)}-{group(c.market)}.md"


def _table(head: list[str], rows: list[list], right: tuple[int, ...] = ()) -> str:
    if not rows:
        return ""
    clean = lambda x: str(x).replace("|", "/").replace("\n", " ").replace("<", "&lt;")  # noqa: E731
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---:" if i in right else "---" for i in range(len(head))) + "|", *("| " + " | ".join(map(clean, r)) + " |" for r in rows)]) + "\n"


def began(c: Case) -> float:
    return c.trade["entry_ts"] if c.account else c.ts


def money(c: Case) -> str:
    return rs(c.trade["net"]) if c.account and c.trade["exit_ts"] else "open" if c.account else f"{c.r:+.2f}" if c.end else "open"


# -- one case ----------------------------------------------------------------------------------------------
def facts(c: Case) -> str:
    f, k = c.facts, c.market
    rows = []
    for tf in ("5m", "15m", "1h", "4h"):
        if tf in f["candles"]:
            say, pat, old = f["candles"][tf]
            rows.append([tf, old, say, pat])
    out = _table(["Candle", "Three before", "Forming at that second", "Shape"], rows)
    o = f["orders"]
    say = lambda x: "not known" if x is None else f"{abs(x):.0%} more {'bought' if x > 0 else 'sold'}" if abs(x) >= 0.005 else "even"  # noqa: E731
    out += "\n" + _table(["Before the signal", *(n for n in ("1 minute", "5 minutes", "15 minutes", "1 hour", "4 hours"))],
                         [["Orders", *(say(o[n]) for n in (1, 5, 15, 60)), ""], ["Price", "", "", *(f"{f['moved'][n][0]:+,.2f}" for n in ("15m", "1h", "4h"))]])
    out += "\nThe orders are an estimate from the rupees traded in rising and falling minutes, because the test does not save its order flow.\n"
    if f.get("stocks") is not None:
        out += f"\nOf the 50 stocks, {f['stocks']:.0%} by weight had gone up in the last 15 minutes.\n"
    if f.get("vix"):
        out += f"\nIndia VIX: {f['vix']:.2f}, so options expected NIFTY to move about {f['vix'] / 252 ** 0.5:.1f}% in a day, up or down.\n"
    x = f.get("busy") or {}
    if x.get("start"):
        out += f"\nThe signal came at {price(x['start'][0])} to {price(x['start'][1])}, {'the busiest price' if x['start'][2] else 'a busy price'} of the day before. {SPOT[x['spot']]}.\n"
    lo, hi = f["range"]
    out += f"\nRange of the last 6 hours: {price(lo)} to {price(hi)}." + (f" Average price of the day: {price(f['average'])}." if f["average"] else "") + "\n"
    return out


def why_side(c: Case) -> str:
    side = "up" if c.side > 0 else "down"
    r = reasons(c.why, c.side) if c.base else []
    if r:
        return f"The system expected price to go **{side}** because " + "; ".join(r) + "."
    return f"The system expected price to go **{side}**: {c.why}." if c.why else f"The system expected price to go {side}. Its message of this moment was not kept."


def likely(c: Case) -> str:
    w = cause(c)
    return " And: ".join(f"{WARN[k]}. {c.warn[k][0].upper() + c.warn[k][1:]}." for k in w)


def full(c: Case, picture_at: str = "") -> str:
    """A paper trade with everything that is known about it."""
    t, k = c.trade, c.market
    out = [f"### {ist(began(c), '%H:%M')} {BUY[c.side]}{'' if c.market == NIFTY else ' ' + named(c.market)}, {SETUPS.get(c.setup, c.setup)}: {money(c)}", "", f"**{END[c.result]}.** {c.told}", ""]
    if likely(c):
        out += [f"**Most likely cause:** {likely(c)}", ""]
    if picture_at:
        out += [f"![Chart of the trade]({picture_at})", ""]
    out += ["**Why this direction?** " + why_side(c), ""]
    if c.result in ("right", "gain"):
        head = "Speaking against it, and still it worked" if c.warn else ""
    else:
        head = "What spoke against it at that second"
    if c.warn:
        out += [f"**{head}:**", "", *(f"- {WARN[w]}: {x}." for w, x in c.warn.items()), ""]
    elif c.result not in ("right", "gain"):
        out += ["**Nothing on the list of warnings spoke against it.** A loss of this kind belongs to the odds, or the list lacks something.", ""]
    if c.flip is not None:
        out += [f"**The opposite trade** with the same stop and target would have {'gained' if c.flip > 0 else 'lost'} {abs(c.flip):.1f} times its stop, after costs" + (", so neither side worked." if c.flip <= 0 and c.result not in ("right", "gain", "open") else "."), ""]
    lines = [f"Contract: {t['symbol']}, {t['lots']} lots, {t['note']}." if t["note"] else f"Contract: {t['symbol']}, {t['lots']} lots.",
             f"Price {price(c.price)}, stop {price(c.price - c.side * c.stop)}, target {price(c.price + c.side * c.target)}. Planned risk {rs(t['risk'], False)}."]
    if t["exit_ts"]:
        lines.append(f"In at {ist(t['entry_ts'], '%H:%M:%S')}, out at {ist(t['exit_ts'], '%H:%M:%S')} ({t['reason']}). Before costs {rs(t['gross'])}, costs {rs(t['costs'], False)}.")
        past = c.side * (c.price - c.side * c.stop - t["exit_spot"])
        if t["reason"] == "stop-loss" and past > 0.25 * c.stop:
            lines.append(f"Price jumped over the stop: the exit was {price(past)} beyond it, so the loss was larger than planned.")
        lines.append(f"The option cost ₹{t['premium_in']:,.2f} and was sold at ₹{t['premium_out']:,.2f}.")
        if t["gross"] <= 0 < c.side * (t["exit_spot"] - t["entry_spot"]):
            lines.append("Price went the right way, but the option lost value: time and falling expected movement cost more than the move brought.")
    good, bad, h = c.facts.get("after", (0, 0, 0))
    if h:
        lines.append(f"In the {h:.1f} hours after the end, measured from the entry, price went at most {price(max(good, 0))} the right way and {price(max(bad, 0))} the wrong way.")
    out += ["**The numbers:**", "", *(f"- {x}" for x in lines), "", "<details><summary>Candles and orders at that second</summary>", "", facts(c), "", "</details>", ""]
    return "\n".join(out)


def short(c: Case) -> str:
    """A signal beside the account."""
    k = c.market
    head = f"**{ist(c.ts, '%H:%M')} {BUY[c.side]}{'' if c.market == NIFTY else ' ' + named(c.market)}, {SETUPS.get(c.setup, c.setup)}** at {price(c.price)}: {END[c.result].lower()}" + (f", {c.r:+.2f} times the stop" if c.end else "") + "."
    f = c.facts
    say, pat, old = f["candles"].get("15m", ("", "", ""))
    o = f["orders"]
    lines = [why_side(c)]
    if cause(c):
        lines.append("**Most likely cause:** " + "; ".join(WARN[w][0].lower() + WARN[w][1:] for w in cause(c)) + ".")
    if c.refused:
        lines.append(f"Not traded: {c.refused}.")
    if c.told:
        lines.append(c.told)
    if c.warn:
        lines.append("Against it: " + "; ".join(f"{WARN[w][0].lower() + WARN[w][1:]}" for w in c.warn) + ".")
    lines.append(f"15-minute candle: {say}{', ' + pat if pat else ''} (before: {old}). Orders of 5 minutes {'not known' if o[5] is None else format(o[5], '+.0%')}, of 15 minutes {'not known' if o[15] is None else format(o[15], '+.0%')}.")
    if c.flip is not None:
        lines.append(f"The opposite trade: {c.flip:+.2f}.")
    return f"- {head}\n" + "\n".join(f"  {x}" for x in lines)


# -- all together --------------------------------------------------------------------------------------------
def _luck(x: np.ndarray, flag: np.ndarray, group: np.ndarray, times: int = 2000) -> float:
    """How often a difference this large comes up when the warning is dealt out by chance. Signals of the same market, side and hour count as one."""
    ids = np.unique(group)
    m = np.array([x[group == g].mean() for g in ids])
    w = np.array([flag[group == g].mean() for g in ids])
    d = lambda w: abs(np.average(m, weights=w + 1e-9) - np.average(m, weights=1 - w + 1e-9))  # noqa: E731
    real, rng = d(w), np.random.default_rng(3)
    return (1 + sum(d(rng.permutation(w)) >= real for _ in range(times))) / (times + 1)


def warnings(cs: list[Case]) -> list[dict]:
    """Does a warning tell losers from winners? Only then would it be worth a rule."""
    done = [c for c in cs if c.end]
    if len(done) < 2 * SURE:
        return []
    x = np.array([c.r for c in done])
    g = np.array([f"{c.market}{c.side}{int(c.ts // 3600)}" for c in done])
    out = []
    for w in WARN:
        on = np.array([w in c.warn for c in done])
        if w in ("weak", "sideways"):
            use = np.array([c.base for c in done])
        else:
            use = np.ones(len(done), bool)
        a, b = on & use, ~on & use
        if a.sum() < 3 or b.sum() < 3:
            continue
        n = min(len(np.unique(g[a])), len(np.unique(g[b])))
        out.append(dict(key=w, n=int(a.sum()), win=float((x[a] > 0).mean()), mean=float(x[a].mean()), n0=int(b.sum()), win0=float((x[b] > 0).mean()), mean0=float(x[b].mean()), few=n,
                        luck=_luck(x[use], on[use].astype(float), g[use])))
    return sorted(out, key=lambda r: r["mean"] - r["mean0"])


def _says(r: dict) -> str:
    if r["few"] < SURE:
        return "too few yet"
    d = r["mean"] - r["mean0"]
    if r["luck"] > 0.05:
        return "could be luck"
    return f"{'worse' if d < 0 else 'better'} with it" + (", quite clear" if r["luck"] < 0.003 else ", needs more")


def stand_out(done: list[Case], told: list[dict]) -> list[str]:
    """The three or four things that matter most so far, in plain words."""
    out, lost, won = [], [c for c in done if c.trade["net"] <= 0], [c for c in done if c.trade["net"] > 0]
    total = lambda v: rs(sum(c.trade["net"] for c in v))  # noqa: E731
    b, s = [c for c in done if c.side > 0], [c for c in done if c.side < 0]
    if b and s:
        out.append(f"{len(b)} buys made {total(b)}, {len(s)} sells made {total(s)}.")
    only = [(w, v) for w in WARN if len(v := [c for c in lost if w in c.warn]) >= 3 and not any(w in c.warn for c in won)]
    for w, v in sorted(only, key=lambda x: sum(c.trade["net"] for c in x[1]))[:3]:
        out.append(f"{WARN[w]}: {len(v)} losing trades ({total(v)}) and no winning one had this.")
    if told:
        yes, no = [x for x in told if x["good"]], [x for x in told if x["bad"] and not x["good"]]
        out.append(f"NIFTY made {len(told)} large moves within a day. The system had a trade in the right direction in {len(yes)} of them, only a wrong one in {len(no)} and none in {len(told) - len(yes) - len(no)}. "
                   f"In {sum(any('saw no' in w for w in x['why']) for x in told)} of them it did not see the trend.")
    return out


def ideas(cs: list[Case]) -> list[str]:
    """The two videos of 29 December, counted on every followed signal."""
    done = [c for c in cs if c.end]
    line = lambda n, v: [n, len(v), f"{np.mean([c.r > 0 for c in v]):.0%}", f"{np.mean([c.r for c in v]):+.2f}"]  # noqa: E731
    a = [line(SPOT[k], v) for k in SPOT if (v := [c for c in done if (c.facts.get("busy") or {}).get("spot") == k])]
    b = [line(n, v) for _, n in BANDS if (v := [c for c in done if c.facts.get("vix") and band(c.facts["vix"]) == n])]
    if not a and not b:
        return []
    out = ["\n## Two ideas from the videos of 29 December", "", "All followed signals, after costs, in units of the stop. Only written down; the test does not use it.", ""]
    if a:
        out += ["**Prices where much was traded the day before.** The video expects price to turn there.", "", _table(["The signal", "Signals", "Won", "Average"], a, (1, 2, 3))]
    if b:
        out += ["", "**India VIX at the signal.** It says how far price may go, not which way.", "", _table(["India VIX", "Signals", "Won", "Average"], b, (1, 2, 3))]
    return out


def front(a: dict, cs: list[Case], told: list[dict], charts: dict[str, Chart], now: float, wrong: list[str], papers: list[follow.Paper]) -> str:
    own = [c for c in cs if c.account]
    done = [c for c in own if c.trade["exit_ts"]]
    lost = [c for c in done if c.trade["net"] <= 0]
    out = ["# Why the trades went as they did", "",
           f"Notes on the test `{a['test']}`, {ist(a['began'])} to {ist(a['seen'])}, India time. Paper money only. Written by a separate program that only reads what the test publishes; the test does not know of it.", "",
           f"**{len(done)} paper trades closed, {len(done) - len(lost)} with a gain, together {rs(sum(c.trade['net'] for c in done))}.** Beside them {sum(c.end > 0 for c in cs)} signals were followed to their end on price alone.", ""]
    x = stand_out(done, told)
    if x:
        out += ["## What stands out so far", "", *(f"- {q}" for q in x), "", f"{len(done)} trades are too few for a proof. Compare with the table of all signals below.", ""]
    by = defaultdict(list)
    for c in done:
        by[c.result].append(c)
    out += ["## What went wrong in the paper trades", "", _table(["What happened", "Trades", "Result"], [[END[k], len(v), rs(sum(c.trade["net"] for c in v))] for k, v in sorted(by.items(), key=lambda x: sum(c.trade["net"] for c in x[1]))], (1, 2))]
    out += ["\n### Each trade and its most likely cause", "", _table(["In", "Trade", "Result", "What happened", "Most likely cause"],
            [[f"[{ist(began(c))}]({page_of(c)})", f"{named(c.market)}, {BUY[c.side].lower()}, {SETUPS.get(c.setup, c.setup)}", rs(c.trade["net"]), END[c.result], "; ".join(WARN[w] for w in cause(c)) or ("" if c.result in ("right", "gain") else "No warning fits; it may simply be the odds")] for c in reversed(done)], (2,))]
    cnt = defaultdict(list)
    for c in done:
        for w in c.warn:
            cnt[w].append(c)
    out += ["\n### What spoke against them at the entry", "", "Known at that second, not afterwards. A warning that winners had just as often explains nothing, so both are counted.", "",
            _table(["Warning", "In losing trades", "In winning trades", "Result of trades with it"],
                   [[WARN[w], f"{sum(c.trade['net'] <= 0 for c in v)} of {len(lost)}", f"{sum(c.trade['net'] > 0 for c in v)} of {len(done) - len(lost)}", rs(sum(c.trade["net"] for c in v))]
                    for w, v in sorted(cnt.items(), key=lambda x: sum(c.trade["net"] for c in x[1]))], (1, 2, 3))]
    ws = warnings(cs)
    if ws:
        out += ["\n## Which warnings tell losers from winners", "", "All followed signals of all setups. Results after costs, in units of the stop. This table decides what is worth a rule after the weekly report. With so many warnings tested at once, one of them looks good by luck now and then, so only \"quite clear\" counts.", "",
                _table(["Warning", "Signals with it", "Won", "Average", "Without it", "Won", "Average", "What it says"],
                       [[WARN[r["key"]], r["n"], f"{r['win']:.0%}", f"{r['mean']:+.2f}", r["n0"], f"{r['win0']:.0%}", f"{r['mean0']:+.2f}", _says(r)] for r in ws], (1, 2, 3, 4, 5, 6))]
    out += follow.told(papers, _table) + ideas(cs)
    rows = []
    for s in SETUPS:
        v = [c for c in cs if c.setup == s and c.end]
        f = [c.flip for c in v if c.flip is not None]
        if v:
            res = defaultdict(int)
            for c in v:
                res[c.result] += 1
            top = max((k for k in res if k not in ("right", "gain")), key=lambda k: res[k], default="")
            rows.append([SETUPS[s], len(v), f"{np.mean([c.r > 0 for c in v]):.0%}", f"{np.mean([c.r for c in v]):+.2f}", f"{np.mean(f):+.2f}" if f else "", f"{END[top]} ({res[top]})" if top else ""])
    out += ["\n## Would the opposite trade have been better?", "", "Every signal is compared with the opposite trade at the same second, with the same stop and target, after costs.", "",
            _table(["Setup", "Signals", "Won", "Average", "Opposite trade", "Most common way to lose"], rows, (1, 2, 3, 4))]
    rows = []
    for m, side in ((m, s) for m in ("nifty", "stocks") for s in (1, -1)):
        v = [c for c in cs if group(c.market) == m and c.side == side and c.end]
        if v:
            rows.append(["NIFTY 50" if m == "nifty" else "Stocks", BUY[side], len(v), f"{np.mean([c.r > 0 for c in v]):.0%}", f"{np.mean([c.r for c in v]):+.2f}"])
    out += ["", _table(["Market", "Side", "Signals", "Won", "Average"], rows, (2, 3, 4))]
    rows = []
    for x in sorted(told, key=lambda x: -x["move"].a):
        m = x["move"]
        did = [f"{len(v)} trade{'s' if len(v) > 1 else ''} {w} it, " + (rs(sum(c.trade['net'] for c in v if c.trade['exit_ts'])) if any(c.trade['exit_ts'] for c in v) else "still open") for v, w in ((x["good"], "with"), (x["bad"], "against")) if v] or ["no trade"]
        why = list(x["why"]) if not x["good"] or x["why"] else []
        if x["first"]:
            why.append(f"beside the account, {x['first'][0]} saw it at {ist(x['first'][1], '%H:%M')} at {price(x['first'][2])}")
        rows.append([named(m.market), f"{ist(m.a)} to {ist(m.b, '%H:%M')}" + ("" if m.done else ", still going"), f"{price(m.p)} → {price(m.q)} ({m.share:+.1%})", "; ".join(did), ". ".join(w[0].upper() + w[1:] for w in why)])
    out += ["\n## Large moves, and what the system did", "", _table(["Market", "When", "Move", "The system", "Why"], rows) or "None yet.\n"]
    out += ["\n## News beside the test", "", "The test itself uses only the announcements of the stock exchange and the central bank, and only to block a trade or make it smaller. Here the wider news is written down next to the price, so that the weekly report can say whether it would have helped.", ""]
    coming = [x for x in a["calendar"] if x["ts"] > now]
    if coming:
        out += ["Planned numbers and speeches of India and the United States still to come:", "", *(f"- {ist(x['ts'], '%a %d %b, %H:%M')}: {x['title']}{', important' if x['big'] else ''}" for x in coming[:12]), ""]
    out += [f"All headlines with the price after each: [news.md](news.md)", "", "## All notes", ""]
    pages = sorted({page_of(c) for c in cs}, reverse=True)
    for p in pages:
        v = [c for c in cs if page_of(c) == p]
        tr = [c for c in v if c.account]
        out.append(f"- [{p[6:-3]}]({p}): {len(tr)} paper trade{'' if len(tr) == 1 else 's'}, {len(v)} signals")
    out += ["", "Every signal as a table: [data/signals.csv](data/signals.csv)", "",
            "How a cause is decided: *wrong direction* if price never got as far as half the target or one stop distance before it was stopped; *turned round* if it did; *stopped out first* if price reached the target within four hours after the stop, before going another stop distance the wrong way. "
            "The limits of the warnings were fixed on 28 December, before the first trade, and stay the same all week. After the market has closed, what is known then decides."]
    if wrong:
        out += ["", "Not read this time: " + "; ".join(wrong) + "."]
    return "\n".join(out) + "\n"


def write(a: dict, cs: list[Case], charts: dict[str, Chart], orders: dict[str, Orders], folder: Path, now: float, wrong: list[str]) -> None:
    (folder / "notes").mkdir(parents=True, exist_ok=True)
    (folder / "charts").mkdir(exist_ok=True)
    days = sorted({int((t + 19800) // 86400) for t in charts[NIFTY].t if t >= a["began"] - 3600}) if NIFTY in charts else []
    told = [moves.tell(m, cs) for d in days for m in moves.find(charts[NIFTY], NIFTY, d * 86400 + 13500, close_of(d * 86400 + 13500))]        # each day for itself: nobody can trade the gap overnight
    try:
        papers = follow.run(a["candles"], ist_date(a["began"]), now)
    except (ValueError, IndexError, KeyError, ZeroDivisionError) as x:                      # a fault here must not cost the other notes
        papers, wrong = [], [*wrong, f"the video's trade: {type(x).__name__}"]
    (folder / "README.md").write_text(front(a, cs, told, charts, now, wrong, papers))
    by = defaultdict(list)
    for c in cs:
        by[page_of(c)].append(c)
    for p, v in by.items():
        c0 = v[0]
        out = [f"# {'NIFTY 50' if c0.market == NIFTY else 'Stocks of the NIFTY 50'}, {ist(c0.ts, '%A %d %B')}", "", "[All notes](../README.md). Times are India time.", ""]
        own = [c for c in v if c.account]
        out += ["## Paper trades", ""] + ([] if own else ["None on this day.", ""])
        for c in reversed(own):
            svg = picture(c, charts[c.market], orders[c.market], now)
            if svg:
                (folder / "charts" / f"{c.key}.svg").write_text(svg)
            out.append(full(c, f"../charts/{c.key}.svg" if svg else ""))
        for head, w in (("Signals of the main setups that were not traded", [c for c in v if c.base and not c.account]), ("Signals of the other setups, followed beside the account", [c for c in v if not c.base])):
            if w:
                out += [f"## {head}", "", "Results are in units of the stop, after costs.", "", *(short(c) for c in reversed(w)), ""]
        (folder / p).write_text("\n".join(out))
    news = []
    for x in sorted(everything(a), key=lambda x: -x["ts"]):
        if x["ts"] > now:
            continue
        cells = []
        for v in ([k for k in x["markets"] if k == NIFTY], [k for k in x["markets"] if k != NIFTY][:3]):
            say = []
            for k in v:
                r, t = reaction(x, charts[k], now) if k in charts else None, x["tone"].get(k, 0)
                say.append(("" if k == NIFTY else f"{named(k)} ") + ("▲ " if t > 0 else "▼ " if t < 0 else "") + ("" if r is None else f"{r[0]:+.2%}" + (" **large**" if abs(r[1]) >= 2 else "")))
            cells.append(", ".join(say))
        news.append([ist(x["ts"]), f"[{x['title'].replace('[', '(').replace(']', ')')}]({x['link']})" if x["link"] else x["title"], x["source"], *cells])
    hit = tone_right(a, charts, now)
    (folder / "news.md").write_text("# News and planned events\n\n[All notes](README.md). ▲ and ▼ say which way the words of the headline point, by a simple word list. The number is the move in the hour after it; large means at least twice the usual hour. "
                                    "Empty where the market was closed or the hour is not over.\n\n" + hit + "\n" + _table(["India time", "Headline", "Source", "NIFTY 50", "Stocks named"], news))
    (folder / "data").mkdir(exist_ok=True)
    (folder / "data" / "signals.csv").write_text(sheet(cs))
    (folder / "data" / "video-trades.csv").write_text(follow.sheet(papers))


def tone_right(a: dict, charts: dict[str, Chart], now: float) -> str:
    rows = []
    for name, pick in (("NIFTY 50", lambda k: k == NIFTY), ("Stocks named", lambda k: k != NIFTY)):
        x = [(t, r[0]) for n in a["news"] for k, t in n["tone"].items() if t and pick(k) and k in charts and (r := reaction(n, charts[k], now))]
        if x:
            rows.append([name, len(x), f"{np.mean([t * r > 0 for t, r in x]):.0%}"])
    return "How often price went the way of the headline in the next hour (50% is a coin flip):\n\n" + _table(["Market", "Headlines with a direction", "Right"], rows, (1, 2)) if rows else ""


def sheet(cs: list[Case]) -> str:
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["time_india", "market", "setup", "side", "price", "stop_distance", "target_distance", "system_reason", "refused_because", "paper_trade", "result", "stop_units_after_costs", "rupees", "opposite_trade",
                "move_15m", "move_1h", "move_4h", "move_24h", "orders_1m", "orders_5m", "orders_15m", "orders_60m", "place_in_6h_range", "day_average", "candle_5m", "candle_15m", "candle_1h", "candle_4h", "best", "worst", *WARN])
    n = lambda x, d=4: "" if x is None else round(x, d)  # noqa: E731
    for c in cs:
        q = c.facts
        w.writerow([ist(c.ts, "%Y-%m-%d %H:%M:%S"), c.market, SETUPS.get(c.setup, c.setup), BUY[c.side].lower(), n(c.price, 3), n(c.stop, 3), n(c.target, 3), c.why, c.refused, int(c.account), END[c.result], n(c.r, 3) if c.end else "",
                    round(c.trade["net"]) if c.account and c.trade["exit_ts"] else "", n(c.flip, 3), *(n(q["moved"][k][0], 3) for k in ("15m", "1h", "4h", "24h")), *(n(q["orders"][k]) for k in (1, 5, 15, 60)), n(q["place"], 3), n(q["average"], 3),
                    *(". ".join(x for x in q["candles"].get(k, ("", "", ""))[:2] if x) for k in ("5m", "15m", "1h", "4h")), n(q.get("best"), 3), n(q.get("worst"), 3), *(int(k in c.warn) for k in WARN)])
    return f.getvalue()
