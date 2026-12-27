import json
import time as clock
from datetime import date, datetime, time, timedelta

import numpy as np
import pytest

from n50.app.engine import Engine
from n50.broker.base import BrokerError
from n50.broker.ratelimit import RateLimiter
from n50.broker.sim import SimMarket
from n50.broker.upstox import NIFTY_KEY, Upstox, read_message
from n50.config import Settings
from n50.context.odds import KEYS, LiveOdds, gather
from n50.context.tape import FlowBoard, Tape
from n50.market.clock import IST, epoch
from n50.market.model import ClosedCandle, Side, Tick
from n50.market.universe import members
from n50.research.scoreboard import Scoreboard
from n50.signals.idea import Idea
from n50.signals.live import DayTrend, Momentum, OrderFlow
from n50.signals.pace import pace
from n50.store import Journal
from n50.trade.pricing import ModelOptions

DAY = date(2026, 12, 28)
O = epoch(DAY, time(9, 15))
M = members(DAY)


# -- the tape -----------------------------------------------------------------------------------
def test_volume_is_signed_by_the_quote_before_the_trade():
    t = Tape("X")
    t.update(Tick("X", O, 100, 1000, None, 99.9, 100.1))        # first sight of the day's total is not a trade
    assert t.bought == t.sold == 0
    t.update(Tick("X", O + 1, 100.1, 1500, None, 100.0, 100.2))  # at the old ask: bought
    t.update(Tick("X", O + 2, 100.0, 1700, None, 99.9, 100.1))   # at the old bid: sold
    assert (t.bought, t.sold, t.delta) == (500, 200, 300)
    t.update(Tick("X", O + 3, 100.0, 1600, None, 99.9, 100.1))   # a total that goes backwards is ignored
    t.update(Tick("X", O + 4, 100.1, 1700, None, 99.9, 100.1))
    assert (t.bought, t.sold) == (500, 200)


def history(vol, days=5):
    out = []
    for d in range(1, days + 1):
        o = O - d * 86400
        out += [ClosedCandle("X", "1m", o + 60 * k, o + 60 * k + 60, 100, 100, 100, 100, vol) for k in range(375)]
    return sorted(out, key=lambda c: c.start)


def feed(t, minute, qty, buy, price, n=6):
    for k in range(n):
        t._total = t._total or 0
        px = price
        t._bid, t._ask = px - 0.05, px + 0.05
        t.update(Tick("X", O + 60 * minute + 9 * k, px + (0.05 if buy else -0.05), t._total + qty / n, None, px - 0.05, px + 0.05))


def test_order_push_compares_with_the_usual_trade_of_that_minute():
    t = Tape("X")
    for c in history(600):
        t.usual.add(c)
    for m in range(10):
        feed(t, m, 600, m >= 5, 100)
    now = O + 600
    assert t.push(now, 5) == pytest.approx(1.0, abs=0.03) and t.lean_now(now, 5) == 1
    assert t.push(now, 10) == pytest.approx(0.0, abs=0.03) and t.busy(now, 5) == pytest.approx(1, abs=0.03)


def test_a_burst_of_one_sided_trade_leaves_a_block():
    t = Tape("X")
    for c in history(600):
        t.usual.add(c)
    for m in range(5):
        feed(t, m, 600, m % 2 == 0, 100)
    assert not t.blocks
    feed(t, 5, 3000, True, 101)
    feed(t, 6, 600, True, 102)
    b = t.block(Side.LONG)
    assert b and b.side is Side.LONG and b.low <= 101.05 <= b.high < 102 and b.times > 2.5 and b.made == O + 360
    t.price = 99
    assert t.block(Side.LONG) is None  # price fell through it


def test_big_volume_on_both_sides_is_not_a_block():
    t = Tape("X")
    for c in history(600):
        t.usual.add(c)
    feed(t, 0, 3000, True, 100)
    feed(t, 0, 3000, False, 100)
    feed(t, 1, 600, True, 100)
    assert not t.blocks


def test_points_added_to_nifty_follow_the_index_formula():
    b = FlowBoard(M)
    b.nifty_prev = b.nifty = 26000.0
    for m in M:
        b.tapes[m.symbol].update(Tick(m.symbol, O, 101, 10, prev_close=100))
    rows = b.refresh(O + 1)
    assert sum(r.points for r in rows) == pytest.approx(260)  # every stock up 1% is the index up 1%
    big = next(r for r in rows if r.symbol == "HDFCBANK")
    assert big.points == pytest.approx(26000 * big.weight / 100 * 0.01)


# -- the odds -----------------------------------------------------------------------------------
def test_the_odds_formula_with_measured_starting_values():
    o = LiveOdds()
    assert o.read({}) == 0.5
    assert o.read(dict(vwap=1, breadth=1, futures=1)) == pytest.approx(1.04 * 1.06 * 1.04 / (1 + 1.04 * 1.06 * 1.04))
    assert o.read(dict(vwap=-1)) == pytest.approx(1 / 2.04)
    assert o.read(dict(stocks=1, waiting=1)) == 0.5  # not proven yet
    assert max(o.read(dict.fromkeys(KEYS, k)) for k in (1, -1)) < .55  # nothing claims more than history showed


def play(o, rng, true, n):
    for k in range(n):
        e = {q: int(rng.integers(-1, 2)) for q in KEYS}
        o.read(e)
        z = sum(true.get(q, 0) * v for q, v in e.items())
        o.follow(k * 100, 100, 1)
        o.follow(k * 100 + 1, 102 if rng.random() < 1 / (1 + np.exp(-z)) else 98, 1)


def test_odds_learn_what_works_and_unlearn_what_does_not():
    o = LiveOdds()
    play(o, np.random.default_rng(2), {"stocks": np.log(1.6)}, 2500)
    assert o.multiplier("stocks") == pytest.approx(1.6, abs=.15)
    assert all(abs(o.multiplier(k) - 1) < .12 for k in KEYS if k != "stocks")


def test_learning_survives_a_restart(tmp_path):
    f = tmp_path / "m.json"
    a = LiveOdds(f)
    play(a, np.random.default_rng(3), {}, 50)
    b = LiveOdds(f)
    assert b.w == pytest.approx(a.w) and b.score() == a.score() and b.seen == a.seen
    d = json.loads(f.read_text())
    d["start"][0] = 1.17  # learned from other starting values, so it no longer applies
    f.write_text(json.dumps(d))
    assert LiveOdds(f).score()["tests"] == 0


def test_an_outcome_is_never_known_early():
    o = LiveOdds()
    o.read(dict(momentum=1))
    assert o.follow(0, 100, 10) is None and o.bet.price == 100
    assert o.follow(5, 109.9, 10) is None and o.score()["tests"] == 0
    assert o.follow(6, 110, 10) == 1 and o.score()["tests"] == 1
    o.follow(7, 110, 10)
    assert o.follow(7 + 1501, 111, 10) is None and o.sideways == 1


def test_evidence_directions():
    k = dict(move5=20, atr5=25, price=101, vwap=90, busy=1.5, stock_push=.2, fut_lean=.3, fut_busy=1, waiting=.2, up_share=.6, down_share=.1, trends=("up", "up", "sideways"))
    assert set(gather(**k).values()) == {1}
    k = {**k, "move5": -20, "price": 80, "stock_push": -.2, "fut_lean": -.3, "waiting": -.2, "up_share": .1, "down_share": .6, "trends": ("down", "down", None)}
    assert set(gather(**k).values()) == {-1}
    assert set(gather(**{**k, "atr5": None, "stock_push": 0, "fut_lean": 0, "waiting": None, "down_share": .2, "trends": (None, None, None)}).values()) == {0}


def test_order_flow_needs_agreement_and_never_trades_against_the_learned_odds():
    b, o = FlowBoard(M), LiveOdds()
    b.nifty = b.nifty_prev = 26000.0
    for m in M:
        b.tapes[m.symbol].update(Tick(m.symbol, O, 100, 10, prev_close=100))
    b.refresh(O + 1)
    ask = lambda **k: (o.read({**dict.fromkeys(KEYS, 0), **k}), OrderFlow().look(O + 600, 26000, 25.0, b, o))[1]  # noqa: E731
    agree = dict(stocks=1, futures=1, vwap=1, breadth=1)
    i = ask(**agree)
    assert i.side is Side.LONG and i.ratio == pytest.approx(2) and i.tags["push"] > 0
    assert ask(stocks=-1, futures=-1, vwap=-1, breadth=-1).side is Side.SHORT
    assert ask(stocks=1, vwap=1, breadth=1) is None and ask(**{**agree, "futures": -1, "momentum": 1, "volume": 1, "frames": 1}) is None
    o.w[KEYS.index("stocks")] = -1.0     # live results have shown that stock orders point the wrong way
    assert ask(**agree) is None


# -- the live scoreboard ---------------------------------------------------------------------------
def idea(**k):
    base = dict(symbol="NIFTY", side=Side.LONG, strategy="x", entry=100.0, stop=90.0, target=120.0, created=O, expires=O + 60, needs_touch=False, atr=10)
    return Idea(**{**base, **k})


def test_scoreboard_benches_a_losing_setup_and_lets_it_back():
    s = Scoreboard(bench_after=5)
    for k in range(5):
        s.add(idea(created=O + k * 100, expires=O + k * 100 + 60))
        s.price("NIFTY", 100, O + k * 100 + 1)
        s.price("NIFTY", 89, O + k * 100 + 2)
    assert "watch only" in s.benched("x") and s.table()[0]["n"] == 5
    for k in range(5, 9):
        s.add(idea(created=O + k * 100, expires=O + k * 100 + 60))
        s.price("NIFTY", 100, O + k * 100 + 1)
        s.price("NIFTY", 121, O + k * 100 + 2)
    assert s.benched("x") is None


# -- a whole live-style day ----------------------------------------------------------------------------
def run_days(edge, days, seed=1, memory=None):
    sim = SimMarket(DAY, seed=seed, nifty_days=22, stock_days=6, edge=edge)
    now = [0.0]
    e = Engine(Settings(), ModelOptions(), Journal(":memory:"), day=DAY, label="Demo", clock=lambda: now[0], memory=memory)
    e.warm(sim.history())
    first = None
    for b in sim.ticks(10):
        d = (b[0].ts + 19800) // 86400
        first = first or d
        if d - first >= days:
            break
        now[0] = b[0].ts
        for x in b:
            e._tick(x)
        e._clock(now[0])
    return e


@pytest.fixture(scope="module")
def real():
    return run_days(0.35, 3)


def test_live_system_finds_a_real_effect(real):
    s, t = real.odds.score(), real.order_test.view()
    assert t["windows"] > 50 and t["real"] > .95 and real.order_test.push(5.0) > 0
    assert not [x for x in real.events if x["kind"] == "error"]
    assert s["tests"] > 40 and s["right"] / s["tests"] > .6 and s["error"] < .24
    assert any(t.strategy in ("order_flow", "stock_block") for t in real.desk.trades)


def test_live_system_does_not_invent_an_effect():
    e = run_days(0.0, 3, seed=2)
    s = e.odds.score()
    assert s["error"] > .235 and s["right"] / s["tests"] < .62 and s["strong"] < .1 * s["tests"]
    assert abs(e.order_test.view()["average"]) < .12
    assert all(t.lots == 1 for t in e.desk.trades if t.trial)


def test_dashboard_data_is_plain_json(real):
    v = real._build(real.now())
    json.dumps(v, allow_nan=False)
    json.dumps(real.candles("NIFTY", "5m"), allow_nan=False)
    json.dumps(real.candles("TCS", "1D"), allow_nan=False)
    assert len(v["flow"]["rows"]) == 50 and len(v["chance"]["table"]) == len(KEYS)


def test_ticks_outside_the_session_are_harmless():
    e = run_days(0.0, 0)
    n = len(e.runners["NIFTY"].pipe.engines["1m"].candles)
    for ts in (O - 480, O - 60, epoch(DAY, time(15, 33)), epoch(DAY, time(15, 39))):
        for s in ("NIFTY", "TCS", "NIFTY-FUT"):
            e._tick(Tick(s, ts, 25000, 100, 10, 24999, 25001, recv_ts=ts, prev_close=24900))
        e._clock(ts)
    assert len(e.runners["NIFTY"].pipe.engines["1m"].candles) == n and e.odds.bet is None


# -- Upstox --------------------------------------------------------------------------------------------
class Answer:
    def __init__(self, data=None, code=200, content=b""):
        self.status_code, self.data, self.content = code, data, content

    def json(self):
        return {"status": "success", "data": self.data}

    def raise_for_status(self):
        pass


EXP = datetime.now(IST).replace(hour=23, minute=59) + timedelta(days=6)
ROWS = [dict(segment="NSE_EQ", instrument_type="EQ", trading_symbol="M&M", instrument_key="NSE_EQ|INE101A01026"),
        dict(segment="NSE_FO", instrument_type="FUT", underlying_symbol="NIFTY", expiry=EXP.timestamp() * 1000, instrument_key="NSE_FO|1", trading_symbol="NIFTY FUT", lot_size=65),
        dict(segment="NSE_FO", instrument_type="CE", underlying_symbol="NIFTY", expiry=EXP.timestamp() * 1000, instrument_key="NSE_FO|2", trading_symbol="NIFTY 26000 CE", strike_price=26000, lot_size=65)]


class Web:
    def __init__(self, answers=()):
        self.log, self.answers = [], list(answers)

    def get(self, url, params=None, headers=None, timeout=None):
        import gzip

        self.log.append((url, params, headers))
        if "assets" in url:
            assert not headers  # the token goes only to the API
            return Answer(content=gzip.compress(json.dumps(ROWS).encode()))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def upstox(*answers):
    return Upstox("tok", session=Web(answers), limiter=RateLimiter((1000, 1)), sleep=lambda s: None)


def test_upstox_history_is_read_in_months_and_drops_the_running_candle():
    now = datetime.now(IST).replace(second=0, microsecond=0)
    d = now.date() - timedelta(days=3)
    while d.weekday() > 4 or d in (date(2026, 12, 25),):
        d -= timedelta(days=1)
    row = lambda t: [t.isoformat(), 100, 102, 99, 101, 500, 0]  # noqa: E731
    a = datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)
    u = upstox(*[Answer({"candles": [row(a + timedelta(minutes=1)), row(a), row(a - timedelta(minutes=8))]})] * 2, Answer({"candles": [row(now)]}))
    c = u.candles("M&M", 1, clock.time() - 40 * 86400, clock.time())
    assert [k.start for k in c] == [int(a.timestamp()), int(a.timestamp()) + 60] and c[0].volume == 500
    urls = [x[0] for x in u.http.log if "historical" in x[0]]
    assert len(urls) == 3 and "NSE_EQ%7CINE101A01026/minutes/1" in urls[0] and "/intraday/" in urls[2]


def test_upstox_option_chain_and_token_error():
    leg = dict(instrument_key="NSE_FO|2", market_data=dict(ltp=150, bid_price=149.5, ask_price=150.5, oi=1e6, volume=5), option_greeks=dict(delta=.5, gamma=.001, iv=14.2))
    u = upstox(Answer([dict(strike_price=26000, call_options=leg, put_options={})]))
    c, = u.option_chain("NIFTY", u.expiries("NIFTY")[0])
    assert (c.lot, c.bid, c.ask, c.token, c.call) == (65, 149.5, 150.5, "NSE_FO|2", True) and c.iv == pytest.approx(.142)
    assert u.http.log[-1][1]["instrument_key"] == NIFTY_KEY
    with pytest.raises(BrokerError, match="token"):
        upstox(Answer(code=401)).quote_key("x")
    assert upstox(OSError(), Answer(code=500), Answer({"a": dict(last_price=5, depth=dict(buy=[dict(price=4)], sell=[dict(price=6)]))})).quote_key("x").ask == 6


def test_upstox_live_message():
    from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb

    m = pb.FeedResponse()
    f = m.feeds["NSE_EQ|A"].fullFeed.marketFF
    f.ltpc.ltp, f.ltpc.ltt, f.ltpc.ltq, f.ltpc.cp = 100.5, 1766000000123, 25, 99.0
    f.vtt, f.atp, f.tbq, f.tsq, f.oi = 5000, 100.1, 700, 300, 0
    q = f.marketLevel.bidAskQuote.add()
    q.bidP, q.askP = 100.45, 100.5
    i = m.feeds[NIFTY_KEY].fullFeed.indexFF
    i.ltpc.ltp, i.ltpc.ltt, i.ltpc.cp = 26000.5, 1766000000999, 25900
    m.feeds["other"].fullFeed.marketFF.ltpc.ltp = 1
    got = {t.symbol: t for t in read_message(pb.FeedResponse.FromString(m.SerializeToString()), {"NSE_EQ|A": "A", NIFTY_KEY: "NIFTY"}, 5.0)}
    assert set(got) == {"A", "NIFTY"}
    a = got["A"]
    assert (a.price, a.qty, a.volume_total, a.bid, a.ask, a.vwap, a.buy_orders, a.sell_orders, a.prev_close, a.oi) == (100.5, 25, 5000, 100.45, 100.5, 100.1, 700, 300, 99, None)
    assert got["NIFTY"].prev_close == 25900 and got["NIFTY"].volume_total is None


def test_paper_starts_and_runs_on_upstox_alone(tmp_path, monkeypatch, capsys):
    """The real start-up path of `n50 paper`, with a stand-in for Upstox's servers."""
    import n50.app.feeds as feeds
    import n50.broker.upstox as up
    import n50.cli as cli

    sim = SimMarket(DAY, seed=4, nifty_days=12, stock_days=4)
    hist = sim.history()
    batches = [b for b, _ in zip(sim.ticks(10), range(6))]
    seen = {}

    class Source:
        def __init__(self, cache=None):
            self.cache = cache

        key = staticmethod(lambda s: NIFTY_KEY if s == "NIFTY" else "EQ|" + s)
        future_key = staticmethod(lambda s: "FUT|" + s)
        expiries = staticmethod(lambda u: [date(2099, 1, 6)])
        candles = staticmethod(lambda s, m, a, b: hist[s] if m == 1 else [])
        option_chain = staticmethod(lambda u, e: [])

        def quote_key(self, k):
            raise BrokerError("closed")

    class Live(up.UpstoxFeed):
        def __init__(self, source=None):
            super().__init__("tok", source)

        def start(self, names, on_tick, on_status=lambda s: None):
            self.names = dict(names)
            back = {v: k for k, v in names.items()}
            assert back["NIFTY"] == NIFTY_KEY and back["NIFTY-FUT"] == "FUT|NIFTY" and back["OI:TCS"] == "FUT|TCS" and len(names) == 103
            on_status("connected")
            for b in batches:
                for t in b:
                    on_tick(t)
            on_tick(Tick("OI:TCS", batches[-1][0].ts, 1, oi=5000.0, recv_ts=0))
            on_tick(Tick("VIX", 0, 13.5, recv_ts=0))
            on_tick(Tick("NIFTY", 0, 1.0, recv_ts=clock.time()))  # a stale first message must be dropped

    def serve(engine, port, open_page):
        clock.sleep(2)
        seen["view"] = engine.ask(lambda: engine._build(engine.now()), 10)
        seen["oi"] = engine.breadth.stocks["TCS"].oi
        seen["errors"] = [e for e in engine.events if e["kind"] == "error"]

    monkeypatch.setattr(up, "Upstox", Source)
    monkeypatch.setattr(up, "UpstoxFeed", Live)
    monkeypatch.setattr(cli, "_serve", serve)
    monkeypatch.setattr(cli, "_groww", lambda: pytest.fail("Groww must not be needed"))
    monkeypatch.setattr(feeds.Feeds, "_news", lambda self: 999.0)
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "tok")
    monkeypatch.setattr("n50.context.news.make_scorer", lambda: None)
    cfg = Settings(data_dir=tmp_path)
    cli.paper(cfg, type("A", (), dict(port=None, no_browser=True))())
    v = seen["view"]
    assert not seen["errors"] and v["mode"] == "paper" and v["vix"] == 13.5 and seen["oi"] == 5000 and v["price"] > 1000
    assert len(v["flow"]["rows"]) == 50 or v["price"]
    assert v["status"]["Upstox live feed"] == "connected" and v["quality"] == "broker ticks"
    saved = list((tmp_path / "ticks").glob("*.jsonl.gz"))
    assert saved and (tmp_path / "journal.db").exists()


def test_first_run_messages_are_clear(monkeypatch):
    from n50 import cli

    for k in ("UPSTOX_ACCESS_TOKEN", "GROWW_TOTP_TOKEN", "GROWW_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ValueError, match="Upstox Analytics Token"):
        cli._source(Settings())
    with pytest.raises(BrokerError, match="internet"):
        Upstox("tok", session=type("Off", (), {"get": lambda *a, **k: (_ for _ in ()).throw(OSError())})()).rows  # noqa: B018


# -- waiting, and momentum ------------------------------------------------------------------------------
def minutes(prices, start=O):
    return [ClosedCandle("NIFTY", "1m", start + 60 * k, start + 60 * k + 60, p, p + 2, p - 2, p) for k, p in enumerate(prices)]


def test_pace_tells_a_run_from_a_range():
    flat = [26000 + 8 * (-1) ** k for k in range(80)]
    q = pace(minutes(flat), 26000, 20)
    assert (q.state, q.side) == ("sideways", 0) and "waiting" in q.text and pace(minutes(flat[:20]), 26000, 20) is None
    q = pace(minutes(flat + [26008 + 4 * k for k in range(1, 15)]), 26068, 20)
    assert (q.state, q.side) == ("fast", 1) and q.since >= 10 and q.lined_up == 1 and q.runs(1) and not q.runs(-1)
    q = pace(minutes([26000 - 1.5 * k + 5 * (k % 2) for k in range(80)]), 25880, 20)
    assert q.side == -1 and q.lined_up == -1


def odds_now(**k):
    o = LiveOdds()
    o.now = {**dict.fromkeys(KEYS, 0), **k}
    return o


def test_momentum_goes_with_the_run_on_the_live_price_and_once_a_day():
    today = minutes([26000 - 1.5 * k + 5 * (k % 2) for k in range(80)])
    q, now = pace(today, 25880, 20), O + 80 * 60 + 17                                # in the middle of a candle
    m = Momentum()
    i = m.look(now, 25880, 20, -15, q, odds_now(stocks=-1))
    assert i.side is Side.SHORT and i.stop > 25880 and i.target == 25880 - 120 and i.ratio >= 2
    assert m.look(now + 5, 25880, 20, -15, q, odds_now()) is None                      # asked again only after a minute
    assert Momentum().look(now, 25880, 20, 15, q, odds_now()) is None                  # wrong side of VWAP
    assert Momentum().look(now, 25880, 20, -15, q, odds_now(stocks=1)) is None         # the 50 stocks are against it
    m.done.add((DAY, q.state))
    assert m.look(now + 90, 25880, 20, -15, q, odds_now()) is None
    flat = pace(minutes([26000 + 8 * (-1) ** k for k in range(80)]), 26000, 20)
    assert Momentum().look(now, 26000, 20, 15, flat, odds_now(stocks=1)) is None


def test_day_trend_now_acts_inside_the_forming_candle():
    today = minutes([26000 + 2 * k for k in range(60)])
    d = DayTrend()
    i = d.look(O + 3600 + 41, 26125, 20, 30, ("up", "up", "up"), today)
    assert i.side is Side.LONG and i.entry == 26125 and "+125 points" in i.reasons[1]
    assert d.look(O + 3600 + 50, 26125, 20, 30, ("up", "up", "up"), today) is None and d.look(O + 3600 + 102, 26125, 20, 30, ("up", "up", "up"), today)


def test_in_a_range_setups_that_need_a_move_wait_and_are_followed(tmp_path):
    e = Engine(Settings(data_dir=tmp_path), ModelOptions(), Journal(tmp_path / "j.db"), day=DAY, label="Paper", clock=lambda: O + 80 * 60)
    p = e.runners["NIFTY"].pipe
    p.levels.minutes, p.last_price, p.engines["5m"].atr = minutes([26000 + 8 * (-1) ** k for k in range(80)]), 26000.0, 20.0
    go = lambda k, side=Side.LONG: Idea("NIFTY", side, k, 26000, 26000 - side * 24, 26000 + side * 48, O + 80 * 60, O + 81 * 60, ("x",), 20)  # noqa: E731
    assert e._wait(go("order_flow"), O + 80 * 60).startswith("wait: NIFTY is sideways") and e._wait(go("opening_range"), O + 80 * 60)
    assert e._wait(go("failed_breakout"), O + 80 * 60)                                 # in the middle of the range
    p.last_price = 25991.0
    assert e._wait(go("failed_breakout"), O + 80 * 60) is None and e._wait(go("failed_breakout", Side.SHORT), O + 80 * 60)
    assert e._wait(go("momentum"), O + 80 * 60).startswith("wait: the base does not agree") and e._live_check(go("order_flow")) == (False, "scored only: trades come through the 1h/4h, 15m and 5m base")
    big = {"1h": "up", "4h": "sideways"}
    for k in big:
        p.engines[k].trend = lambda close, k=k: big[k]
    assert e._wait(go("momentum"), O + 80 * 60) is None and e._wait(go("momentum", Side.SHORT), O + 80 * 60)
    big["4h"] = "down"
    assert e._wait(go("momentum"), O + 80 * 60)                                        # 1 hour and 4 hours disagree
    big.update({"1h": "sideways", "4h": "sideways"})
    p.levels.minutes = minutes([26000 - 1.5 * k + 5 * (k % 2) for k in range(80)])
    p.last_price = 25880.0
    assert e._wait(go("order_flow", Side.SHORT), O + 80 * 60) is None and e._wait(go("failed_breakout"), O + 80 * 60)
