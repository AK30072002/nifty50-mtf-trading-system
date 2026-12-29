"""The NIFTY watcher on a journal written by the real desk, and made-up candles."""
import json
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest

from n50.market.clock import IST, epoch, hours_for, is_trading_day
from n50.market.model import Side
from n50.signals.idea import Idea
from n50.store import Journal
from n50.trade.desk import Desk, Trade
from watcher import archive, cases, news, notes
from watcher.names import NIFTY, STOCKS

DAY = date(2026, 12, 29)
OPEN = hours_for(DAY).open


def candles(seed=1, p=25000.0, days=14, end=None, path=None):
    """1-minute rows of the last market days, the last one following `path` if given."""
    rng, out, d = np.random.default_rng(seed), [], []
    x = DAY.toordinal()
    while len(d) < days:
        if is_trading_day(date.fromordinal(x)):
            d.append(date.fromordinal(x))
        x -= 1
    for q in reversed(d):
        h = hours_for(q)
        n = (h.cash_close - h.open) // 60
        step = rng.normal(0, 2e-4, n)
        c = p * np.exp(np.cumsum(step)) if q != DAY or path is None else path
        o = p
        for i in range(n):
            out.append([h.open + 60 * i, o, max(o, c[i]) + 0.5, min(o, c[i]) - 0.5, float(c[i]), 1e7])
            o = float(c[i])
        p = float(c[-1])
    return [r for r in out if end is None or r[0] + 60 <= end]


def journal(path, trade=True):
    j = Journal(path)
    at = OPEN + 90 * 60
    say = ("1h sideways, 4h sideways", "15m sweep of the last low", "5m entry with live orders")
    i = Idea(NIFTY, Side.LONG, "swing", 24900.0, 24870.0, 24980.0, at, at + 60, say, 15.0, needs_touch=False)
    d = Desk._idea(i)
    j.event("idea", d, at)
    if trade:
        j.event("open", dict(id=1, **d, contract="NIFTY 25000 CE", lots=1, qty=65, premium_in=120.0, premium_now=119.0, entry_spot=24900.0, spot=24900.0, entry_ts=at + 1.5, planned_loss=1200, net=-60, exit_by=epoch(DAY, datetime.strptime("15:15", "%H:%M").time()), paper_only=False, plan={}), at + 1)
        t = Trade(1, NIFTY, "swing", "LONG", "NIFTY 25000 CE", 1, 65, at + 1.5, at + 1200, 24900.0, 24869.0, 24870.0, 24980.0, 120.0, 104.0, 90.0, -1130.0, -1.03, "stop-loss", 0.2, -1.03, DAY.isoformat(), False, "; ".join(say))
        j.event("close", {f: getattr(t, f) for f in Trade.__slots__}, at + 1200)
    k = Idea("RELIANCE", Side.SHORT, "stock_block", 1400.0, 1407.0, 1386.0, at + 600, at + 660, ("large sell orders",), 3.0, needs_touch=False)
    j.event("idea", Desk._idea(k), at + 600)
    j.event("skip", {**Desk._idea(k), "why": "another trade is open", "ts": at + 601}, at + 601)
    return at


@pytest.fixture
def made(tmp_path):
    at = journal(tmp_path / "journal.db")
    fall = np.r_[np.linspace(25050, 24900, 91), np.linspace(24900, 24860, 20), np.linspace(24860, 24700, 264)]
    a = archive.empty()
    archive.add_journal(a, tmp_path / "journal.db", "week-1")
    a["candles"] = {NIFTY: candles(path=fall)} | {s: candles(i + 2, 1400.0, path=1400 * fall / 24900) for i, s in enumerate(STOCKS)}
    return a, at


def test_a_losing_trade_is_explained(made, tmp_path):
    a, at = made
    a["news"] = [dict(ts=at - 600, source="Mint", title="Sensex falls as oil jumps", link="https://a.b/c", markets=[NIFTY], planned=False, tone={NIFTY: -1})]
    cs, charts, orders = cases.build(a, news.everything(a), OPEN + 7 * 3600)
    c = next(c for c in cs if c.market == NIFTY)
    assert c.account and c.result == "wrong" and {"move1h", "stocks", "orders", "weak", "sideways", "news", "average"} <= set(c.warn)
    assert c.flip > 1                                               # the opposite trade reached its target
    r = next(c for c in cs if c.market == "RELIANCE")
    assert r.refused == "another trade is open" and not r.account and r.result in ("right", "gain")
    notes.write(a, cs, charts, orders, tmp_path / "out", OPEN + 7 * 3600, [])
    front = (tmp_path / "out/README.md").read_text()
    page = (tmp_path / "out/notes/2026-12-29-nifty.md").read_text()
    assert "−₹1,130" in front and "Wrong direction" in front and "$" not in front + page and "Large moves" in front
    assert "The option cost ₹120.00 and was sold at ₹104.00" in page and "by weight had" in page
    assert len(list((tmp_path / "out/charts").glob("*.svg"))) == 1 and (tmp_path / "out/notes/2026-12-29-stocks.md").exists()
    archive.save(a, tmp_path / "a.gz")
    assert archive.load(tmp_path / "a.gz")["began"] == a["began"]


def test_nothing_later_is_used(made):
    a, at = made
    cut = json.loads(json.dumps(a))
    cut["candles"] = {k: [r for r in v if r[0] + 60 <= at + 1.5] for k, v in a["candles"].items()}
    x, y = (next(c for c in cases.build(b, [], at + 2)[0] if c.market == NIFTY) for b in (a, cut))
    assert x.warn == y.warn and x.facts["candles"] == y.facts["candles"] and x.facts["orders"] == y.facts["orders"] and x.facts["stocks"] == y.facts["stocks"]


def test_candles_begin_with_the_market(made):
    a, at = made
    ch = cases.build(a, [], at)[1][NIFTY]
    b = ch.frame("1h", at, 24900.0)
    assert {datetime.fromtimestamp(x.start, IST).strftime("%H:%M") for x in b} <= {"09:15", "10:15", "11:15", "12:15", "13:15", "14:15", "15:15"} and b[-1].start == OPEN + 3600


def test_reading_candles():
    asked = []

    def get(url):
        asked.append(url)
        if url == archive.LIST:
            import gzip
            return gzip.compress(json.dumps([dict(trading_symbol=s, instrument_key=f"NSE_EQ|{s}", segment="NSE_EQ", instrument_type="EQ") for s in STOCKS]).encode())
        if "intraday" in url and "RELIANCE" in url:
            raise OSError
        return json.dumps(dict(data=dict(candles=[["2026-12-29T09:16:00+05:30", 2, 3, 1, 2, 10, 0], ["2026-12-29T09:15:00+05:30", 1, 3, 1, 2, 10, 0], ["2026-12-29T15:35:00+05:30", 1, 3, 1, 2, 10, 0]]))).encode()
    a = archive.empty()
    a["began"] = OPEN
    wrong = archive.add_candles(a, OPEN + 7 * 3600, get, 0)
    assert wrong == ["candles of RELIANCE: OSError"] and [r[0] for r in a["candles"][NIFTY]] == [OPEN, OPEN + 60] and a["candles"][NIFTY][0][5] == 20
    assert not any("token" in u.lower() or "authorization" in u.lower() for u in asked)


def test_news():
    t = lambda x: (news.about(x), {k: news.tone(x, k) for k in news.about(x)})  # noqa: E731
    assert t("Nifty slides 200 points as FII selling continues") == ([NIFTY], {NIFTY: -1})
    assert t("Crude oil jumps 4%")[1] == {NIFTY: -1} and t("Crude oil falls on Iran talks")[1] == {NIFTY: 1}
    assert "RELIANCE" in t("Reliance Industries gains after results")[0] and t("Stocks to watch: Infosys, Reliance Industries")[0] == []


def test_it_cannot_touch_the_test():
    code = "".join(p.read_text() for p in (Path(__file__).parents[1] / "src/watcher").glob("*.py"))
    assert not re.search(r"dispatches|subprocess|websocket|ACCESS_TOKEN|Bearer|os\.environ", code)


def test_busy_prices_of_yesterday(made):
    from watcher.busy import Busy, zones
    h = np.r_[np.full(200, 25010.0), np.linspace(25010, 25200, 40), np.full(133, 25210.0), 25240.0, 25270.0]
    z = zones(h, h - 8, np.ones(375))
    assert len(z) == 2 and z[0].top and not z[1].top and z[0].low < 25006 < z[0].high and z[1].low < 25206 < z[1].high
    a, at = made
    before = [r for r in a["candles"][NIFTY] if r[0] < OPEN]
    last = [r for r in before if r[0] >= before[-1][0] - 6 * 3600 - 900]
    path = np.r_[np.full(200, 25006.0), np.linspace(25006, 25200, 40), np.full(133, 25206.0), 25236.0, 25266.0]
    for r, c in zip(last, path):
        r[1:5] = [c, c + 4, c - 4, c]
    b = Busy(a["candles"], NIFTY)
    x = b.look(at, 25212.0, 1, 30.0, 90.0)
    assert x["spot"] == "with" and b.look(at, 25200.0, -1, 30.0, 90.0)["spot"] == "against"
    assert b.look(at, 25100.0, -1, 60.0, 250.0)["ahead"][0] < 25006 and b.look(at, 25100.0, 1, 30.0, 90.0) == dict(spot="none", start=None, ahead=None)
    assert Busy({k: [r for r in v if r[0] < at] for k, v in a["candles"].items()}, NIFTY).look(at, 25212.0, 1, 30.0, 90.0) == x      # today itself is not used


def test_india_vix(made, tmp_path):
    a, at = made
    get = lambda url: json.dumps(dict(data=dict(candles=[["2026-12-29T10:43:00+05:30", 13, 13, 13, 13.5, 0, 0], ["2026-12-29T10:50:00+05:30", 13, 13, 13, 19, 0, 0]] if "intraday" in url else []))).encode()  # noqa: E731
    assert archive.add_vix(a, OPEN + 7 * 3600, get) == [] and [r[1] for r in a["vix"]] == [13.5, 19.0]
    cs, charts, orders = cases.build(a, [], OPEN + 7 * 3600)
    assert next(c for c in cs if c.market == NIFTY).facts["vix"] == 13.5                       # not the later 19
    notes.write(a, cs, charts, orders, tmp_path / "out", OPEN + 7 * 3600, [])
    front = (tmp_path / "out/README.md").read_text()
    assert "Two ideas from the videos" in front and "12 to 15" in front
    assert "move about 0.9% in a day" in (tmp_path / "out/notes/2026-12-29-nifty.md").read_text()

    def no(url):
        raise OSError
    assert archive.add_vix(a, OPEN + 8 * 3600, no) == ["India VIX: OSError"] and len(a["vix"]) == 2


def test_the_videos_trade_is_followed(made, tmp_path):
    from watcher import follow
    a, _ = made
    before = [r for r in a["candles"][NIFTY] if r[0] < OPEN]
    last = [r for r in before if r[0] >= before[-1][0] - 6 * 3600 - 900]
    for r, c in zip(last, np.r_[np.full(200, 25006.0), np.linspace(25006, 25200, 40), np.full(133, 25206.0), 25236.0, 25266.0]):
        r[1:5] = [c, c + 4, c - 4, c]
    path = np.r_[np.full(60, 25290.0), np.linspace(25290, 25212, 40), 25208, 25206, 25207, 25208, 25209, 25210, 25212, 25216, 25224, np.linspace(25226, 25330, 266)]
    today = [r for r in a["candles"][NIFTY] if r[0] >= OPEN]
    for i, (r, c) in enumerate(zip(today, path)):
        o = path[i - 1] if i else c
        r[1:5] = [o, max(o, c) + 1, min(o, c) - 1, float(c)]
    ps = [p for p in follow.run(a["candles"], DAY, OPEN + 7 * 3600) if p.market == NIFTY and p.kind == "video"]
    assert len(ps) == 1 and ps[0].side == 1 and ps[0].how == "target" and ps[0].move == 2 * ps[0].stop and ps[0].r > 0
    p = ps[0]
    cut = {k: [r for r in v if r[0] + 60 <= p.ts] for k, v in a["candles"].items()}      # known at the second of the entry, and not changed later
    q = next(q for q in follow.run(cut, DAY, p.ts) if q.market == NIFTY and q.kind == "video")
    assert (q.entry, q.stop, q.ts, q.how) == (p.entry, p.stop, p.ts, "open")
    early = {k: [r for r in v if r[0] + 60 <= p.ts - 60] for k, v in a["candles"].items()}
    assert not [q for q in follow.run(early, DAY, p.ts - 60) if q.market == NIFTY and q.kind == "video"]
    cs, charts, orders = cases.build(a, [], OPEN + 7 * 3600)
    notes.write(a, cs, charts, orders, tmp_path / "out", OPEN + 7 * 3600, [])
    front = (tmp_path / "out/README.md").read_text()
    assert "The video's own trade, tested live" in front and "Too few yet" in front and (tmp_path / "out/data/video-trades.csv").read_text().count("\n") > 1


def test_a_signal_after_the_last_exit_does_not_stop_the_notes(made):
    """29 December 2026: signals after 3:20 PM ended every round of the notes from then on."""
    a, _ = made
    late = OPEN + 6 * 3600 + 8 * 60                # 3:23 PM
    c = cases.build(a, [], OPEN + 7 * 3600)[0][0]
    c.ts, c.until = late, late - 180
    ch = cases.build(a, [], OPEN + 7 * 3600)
    c.warn.clear()
    cases.look(c, ch[1][c.market], ch[2][c.market], [])
    assert "far" not in c.warn
