from dataclasses import replace
from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from n50.app.engine import Engine
from n50.app.server import make_app
from n50.config import Settings
from n50.context.options import Contract
from n50.market.clock import epoch, ist_date, next_trading_day
from n50.market.model import ClosedCandle, Side
from n50.signals.idea import Idea
from n50.signals.steps import Now, Setup, Steps, View, _returned, because, confirmed, find, trend
from n50.store import Journal
from n50.trade.desk import Position
from n50.trade.pricing import ModelOptions

DAY = date(2026, 12, 28)
O = epoch(DAY, time(9, 15))
T = O + 7200


def view(prices, atr=30.0, way="sideways", last=None, seconds=900):
    """Candles that close at these prices; `last` is (open, high, low, close) of the forming one."""
    c = [ClosedCandle("NIFTY", "x", T + seconds * k, T + seconds * (k + 1), o, max(o, p) + 2, min(o, p) - 2, p) for k, (o, p) in enumerate(zip([prices[0], *prices], prices))]
    e = c[-1].end
    c.append(ClosedCandle("NIFTY", "x", e, e + seconds, *(last or (prices[-1], prices[-1] + 2, prices[-1] - 2, prices[-1]))))
    s = {"up": 1, "down": -1}.get(way, 0)
    return View(c, atr, way, c[-1].close - s * 15, c[-1].close - s * 40, .5)


def climbing(**k):
    """1 hour and 15 minutes up; the forming 15-minute candle took out the last low and came back; price breaks the last 5-minute high."""
    up = [25_700.0 + 12 * n for n in range(26)]
    tf = {"4h": view(up, way="up"), "1h": view([*up[:20], 26_300.0, 26_180.0, 26_090.0, 26_030.0], way="up"), "15m": view([*up[:-1], 26_003.0], way="up", last=(26_003, 26_008, 25_972, 26_000)),
          "5m": view([25_997.0, 25_990.0, 25_984.0, 25_987.0], 18.0, last=(25_987, 26_001, 25_986, 26_000)), "1m": view([25_985.0, 25_988.0, 25_991.0, 25_993.0], 8.0, last=(25_993, 26_001, 25_992, 26_000))}
    return replace(Now(T, 26_000.0, tf, [], None, 1, 0, 4.8), **k)


def test_trend_setup_and_entry_come_from_three_timeframes():
    n, s = climbing(), Steps()
    assert trend(n).side == 1 and trend(climbing(tf={**n.tf, "1h": view([26_000.0] * 26)})).side == 0
    wait = climbing(tf={**n.tf, "5m": view([25_997.0, 26_015.0, 26_018.0, 26_012.0], 18.0, last=(26_012, 26_013, 25_998, 26_000))})
    assert s.look(wait) == [] and s.setup.side == 1 and "Waiting for the 5m entry" in s.now and "sweep of the last low" in s.now
    i, = s.look(replace(n, ts=T + 60))
    assert (i.strategy, i.side) == ("swing", Side.LONG) and i.ratio >= 2 and i.target > 26_050 and i.stop < 25_972 and i.tags["overnight"] and i.reasons[-1] == "5m entry with live orders"
    assert not confirmed(replace(n, stocks=-1), n.tf["5m"], 1) and not confirmed(replace(n, stocks=0), n.tf["5m"], 1)


def test_one_step_down_after_a_quarter_of_an_hour():
    n, s = climbing(), Steps()
    five = view([26_018.0, 26_016.0, 26_014.0, 26_010.0], 18.0, last=(26_010, 26_012, 25_988, 26_000))
    five.c[-2] = replace(five.c[-2], low=25_996.0)
    n = climbing(tf={**n.tf, "5m": five}, marks=[(26_070.0, "yesterday's high")])
    assert s.look(n) == [] and s.look(replace(n, ts=T + 600)) == []
    i, = s.look(replace(n, ts=T + 901))
    assert i.strategy == "step_scalp" and i.target == 26_070 and i.tags["share"] == .5 and i.tags["hold"] == 5400


def test_a_small_put_while_the_15_minutes_run_ahead():
    n = climbing()
    q = replace(n.tf["15m"], fast=25_940.0)
    five = view([25_975.0, 25_985.0, 25_998.0, 26_004.0], 18.0, last=(26_004, 26_014, 25_997, 26_000))
    one = view([26_010.0, 26_008.0, 26_006.0, 26_004.0], 8.0, last=(26_004, 26_004.5, 25_999, 26_000))
    n = climbing(tf={**n.tf, "15m": q, "5m": five, "1m": one}, stocks=-1)
    i = next(i for i in Steps().look(n) if i.strategy == "pullback")
    assert i.side is Side.SHORT and i.target == 25_940 and i.stop > 26_014 and i.tags["share"] == .4


def test_a_chart_pattern_never_starts_a_trade_but_may_support_one():
    n, s = climbing(), Steps()
    calm = replace(view([*[25_700.0 + 12 * k for k in range(25)], 26_003.0], way="up", last=(26_003, 26_008, 25_998, 26_000)), fast=25_998.0, slow=25_960.0)
    only = climbing(tf={**n.tf, "15m": calm})
    assert find(only, calm, 1, "15m")[1] == ["15m pullback to its average"]
    assert s.look(only) == [] and s.setup is None and list(s.passed.values()) == ["15m pullback to its average"]
    q = replace(n.tf["15m"], fast=25_998.0, slow=25_960.0)
    both = find(climbing(tf={**n.tf, "15m": q}), q, 1, "15m")[1]
    assert both[0] == "15m sweep of the last low" and "15m pullback to its average" in both and because("; ".join(both)) == ["sweep of the last"]


def test_the_old_ceiling_is_the_new_floor():
    n, x = climbing(), 25_985.0
    hour = view([25_900.0, 25_950.0, x - 2, 25_950.0, 25_930.0, 25_940.0, 26_040.0], way="up", seconds=3600)      # its high at 25,985 is a turning point

    def go(closes, low=25_987.0):
        q = view(closes, 30.0, "up", last=(25_996, 26_001, low, 26_000))
        q.c[:] = [replace(c, start=c.start + 4 * 3600, end=c.end + 4 * 3600) for c in q.c]
        return _returned(replace(n, tf={**n.tf, "1h": hour, "4h": view([25_700.0] * 9, seconds=14400)}), q, 1)
    assert go([25_930.0, 25_970.0, 25_994.0, 26_030.0, 26_015.0, 25_996.0]) == (x - 9, "return to the broken 1h high")
    assert go([25_930.0, 25_970.0, 25_994.0, 26_004.0, 26_000.0, 25_996.0]) is None                 # never really left it
    assert go([25_930.0, 25_970.0, 25_994.0, 26_030.0, 26_015.0, 25_996.0], 25_970.0) is None       # fell back through it


# -- overnight -------------------------------------------------------------------------------------
@pytest.fixture
def held(tmp_path):
    clock = [epoch(DAY, time(15, 5))]
    e = Engine(Settings(data_dir=tmp_path), ModelOptions(), Journal(tmp_path / "j.db"), day=DAY, label="Paper", clock=lambda: clock[0])
    i = Idea("NIFTY", Side.LONG, "swing", 26_000, 25_960, 26_300, int(O + 3600), int(O + 3660), ("1h up",), 20, tags={"overnight": True})
    c = Contract(symbol="NIFTY26105CE", underlying="NIFTY", strike=26_000, call=True, expiry=epoch(date(2027, 1, 5), time(15, 30)), lot=65, ltp=200, bid=199.5, ask=200.5)
    e.desk.open = [Position(1, i, c, 1, 65, 170.0, 26_000.0, O + 3600, 1500.0, epoch(DAY, time(15, 20)))]
    e.desk.last["NIFTY"] = 26_060.0
    for k in ("15m", "1h", "4h"):
        e.runners["NIFTY"].pipe.engines[k].trend = lambda close: "up"
    return e, clock


def test_nothing_stays_overnight_without_your_yes(held):
    e, clock = held
    e._ask_to_hold(clock[0])
    assert e.hold_ask["id"] == 1 and e.hold_ask["to_go"] == 240 and e.hold_ask["next_day"] == "Tuesday 29 December"
    clock[0] = epoch(DAY, time(15, 20))
    e._ask_to_hold(clock[0])
    e.desk.on_clock(clock[0])
    assert e.hold_ask is None and not e.desk.open and e.desk.trades[0].reason == "time is up"


def test_with_your_yes_it_stays_until_the_next_afternoon_and_is_asked_again(held):
    e, clock = held
    e._ask_to_hold(clock[0])
    e.start()
    try:
        web = TestClient(make_app(e, 8050), base_url="http://127.0.0.1:8050")
        assert web.post("/api/hold/1?yes=true").status_code == 403                                   # not from another website
        assert web.post("/api/hold/1?yes=true", headers={"x-n50": "1"}).json() == {"ok": True}
        assert web.post("/api/hold/1?yes=true", headers={"x-n50": "1"}).json() == {"ok": False}
    finally:
        e.stop()
    p, = e.desk.open
    d = next_trading_day(DAY)
    assert p.exit_by == epoch(d, time(15, 20)) and p.plan["nights"] == 1 and e.journal.load_open(e.mode)[0].exit_by == p.exit_by
    e.desk.on_clock(epoch(DAY, time(15, 25)))
    assert e.desk.open
    e._ask_to_hold(epoch(DAY, time(15, 10)))
    assert e.hold_ask is None                                                                       # asked once a day
    e._ask_to_hold(epoch(d, time(15, 5)))
    assert e.hold_ask["id"] == 1


def test_no_question_when_the_reason_to_hold_is_gone(held):
    e, clock = held
    for change in (lambda: e.desk.last.update(NIFTY=26_005.0), lambda: setattr(e.desk.open[0], "contract", replace(e.desk.open[0].contract, expiry=epoch(DAY, time(15, 30))))):
        change()
        e._ask_to_hold(clock[0])
        assert e.hold_ask is None
        e.desk.last["NIFTY"] = 26_060.0
    e.desk.open[0].contract = replace(e.desk.open[0].contract, expiry=epoch(date(2027, 1, 5), time(15, 30)))
    e.runners["NIFTY"].pipe.engines["1h"].trend = lambda close: "down"
    e._ask_to_hold(clock[0])
    assert e.hold_ask is None and ist_date(clock[0]) == DAY
