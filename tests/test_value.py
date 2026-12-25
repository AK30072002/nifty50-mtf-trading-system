"""The maths that decides whether a trade is worth taking, and which option to buy for it."""
from datetime import date, time
from math import exp, log

import numpy as np
import pytest
from helpers import random_days

from n50.config import Settings
from n50.context.options import YEAR, Contract, black_scholes
from n50.context.tape import Row
from n50.context.volatility import CURVE, IN_SESSION, VolForecast, curve_between, sessions_after, years_left
from n50.market.clock import epoch, hours_for
from n50.market.model import ClosedCandle, Side
from n50.research.ordertest import OrderTest
from n50.research.scoreboard import Scoreboard
from n50.risk.costs import OPTIONS, round_trip
from n50.risk.probability import chance_real
from n50.signals.idea import Idea
from n50.signals.live import DayTrend
from n50.trade.desk import Desk
from n50.trade.pricing import ModelOptions, nearest
from n50.trade.value import _price, best_contract, endings, market_vol, push_from, worth

DAY = date(2026, 12, 28)     # a Monday; options expire on Tuesday the 29th and on 5 January


def at(h, m=0, s=0):
    return epoch(DAY, time(h, m, s))


def exact(p, barrier, target, stop):
    """Chance of the target before the stop with no time limit (gambler's ruin with a push)."""
    k = log(p / (1 - p)) / barrier
    return stop / (target + stop) if k == 0 else (1 - exp(k * stop)) / (exp(-k * target) - exp(k * stop))


# -- how a trade can end ------------------------------------------------------------------------
def test_endings_match_the_exact_formula_when_there_is_time():
    for p in (.4, .5, .55, .63):
        e = endings(at(10), at(15), 26000, 30, 60, 3000, push_from(p, 30))
        assert e.share(1) == pytest.approx(exact(p, 30, 60, 30), abs=.003) and e.chance.sum() == pytest.approx(1)


def test_endings_match_simulated_walks_with_a_time_limit():
    e = endings(at(10), at(15), 26000, 50, 100, 80, push_from(.55, 30))
    rng, got = np.random.default_rng(4), np.zeros(3)
    from n50.trade.value import SPREAD
    for size, w in SPREAD:
        n, sd = 3000, size * 80
        x = (rng.normal(push_from(.55, 30) / 2 * sd * sd / n, sd / np.sqrt(n), (4000, n), ).astype(np.float32)).cumsum(1)
        up, down = np.where((x >= 100).any(1), (x >= 100).argmax(1), 9999), np.where((x <= -50).any(1), (x <= -50).argmax(1), 9999)
        got += w * np.array([(down < up).mean(), (up < down).mean(), ((up == 9999) & (down == 9999)).mean()])
    assert [e.share(k) for k in range(3)] == pytest.approx(got, abs=.025)


def test_without_a_push_the_average_move_is_nothing_and_less_time_means_fewer_targets():
    e = [endings(at(h), at(15, 20), 26000, 50, 150, 130 * f, 0) for h, f in ((10, 1), (14, .5))]
    assert all(abs(np.dot(x.chance, x.move)) < .5 for x in e)
    assert e[1].share(1) < .5 * e[0].share(1) < .125 and e[1].share(2) > e[0].share(2)


def test_a_short_push_is_worth_less_than_a_lasting_one():
    m = [np.dot(e.chance, e.move) for e in (endings(at(10), at(15), 26000, 60, 180, 120, push_from(.55, 30), t) for t in (0, 3600, 1e9))]
    assert abs(m[0]) < .5 < m[1] < m[2]


# -- what the option costs ----------------------------------------------------------------------
def test_trading_clock_skips_weekends_and_runs_down_during_the_session():
    fri, mon = epoch(date(2027, 1, 8), time(15, 30)), epoch(date(2027, 1, 11), time(9, 15))
    e = hours_for(date(2027, 1, 12)).expiring_close
    assert sessions_after(date(2027, 1, 8), date(2027, 1, 12)) == 2
    assert years_left(fri, e) == pytest.approx(2 / 252) and years_left(mon, e) == pytest.approx((1 + IN_SESSION) / 252)
    noon = epoch(date(2027, 1, 11), time(12, 0))
    assert years_left(mon, e) > years_left(noon, e, even=True) > years_left(noon, e) > (1 / 252)     # the opening is the liveliest part


def test_array_prices_match_black_scholes():
    s = np.array([25000.0, 25800, 26000, 26300, 27500])
    for call in (True, False):
        for t in (.0004, .01):
            assert _price(s, 26000, np.full(5, t), .13, call) == pytest.approx([black_scholes(x, 26000, t, 0, .13, call).price for x in s], abs=.01)


def fair_chain(iv, now, spot=26000.0):
    out = []
    for e in (date(2026, 12, 29), date(2027, 1, 5)):
        x = hours_for(e).expiring_close
        for k in range(25500, 26550, 50):
            for call in (True, False):
                p = black_scholes(spot, k, years_left(now, x), 0, iv, call).price
                out.append(Contract(f"{e} {k} {call}", "NIFTY", k, call, x, 65, p, p - .25, p + .25, oi=1e6))
    return out


def test_a_fair_option_with_no_push_loses_exactly_its_costs(monkeypatch):
    now, until, iv = at(10), at(15, 20), .13
    sd = 26000 * iv / 252 ** .5 * np.sqrt(IN_SESSION * curve_between(now, until) / CURVE.sum())     # movement as the option price assumes it
    look = lambda c: worth(c, 26000, 1 if c.call else -1, endings(now, until, 26000, 60, 180, sd, 0), now, .5)  # noqa: E731
    near = [c for c in fair_chain(iv, now) if abs(c.strike - 26000) <= 100]
    unsure = [look(c).average for c in near]
    monkeypatch.setattr("n50.trade.value.SPREAD", ((1.0, 1.0),))
    for c, u in zip(near, unsure):
        v = look(c)
        cost = (c.spread + 2 * .5) * c.lot + round_trip(c.ask, c.bid, c.lot, OPTIONS)
        assert v.average == pytest.approx(-cost, abs=12) and u < v.average + 5     # not knowing the speed is a small extra cost
        assert v.iv == pytest.approx(iv, abs=.002) and 0 < v.loss and 0 < v.worst


def test_cheap_options_and_a_push_make_a_trade_worth_taking():
    now, until = at(10), at(15, 20)
    chain = fair_chain(.12, now)
    look = lambda sd, p: best_contract(chain, 26000, 1, endings(now, until, 26000, 60, 180, sd, push_from(p, 30)), now, max_outlay=18000, max_loss=2500, slippage=.5)[0]  # noqa: E731
    base, lively, pushed = look(110, .5), look(250, .5), look(110, .56)
    assert base.average < 0 < lively.average and pushed.average > 0
    assert pushed.contract.call and pushed.loss <= 2500 and pushed.contract.lot * pushed.contract.ask <= 18000
    assert market_vol(chain, 26000, now) == pytest.approx(.12, abs=.002)


def test_bet_size_follows_the_edge_and_the_account():
    now = at(10)
    e = endings(now, at(15, 20), 26000, 60, 180, 150, push_from(.56, 30))
    v, _ = best_contract(fair_chain(.12, now), 26000, 1, e, now, max_outlay=1e9, max_loss=1e9, slippage=.5)
    small, big = v.best_lots(20_000, 20), v.best_lots(1_000_000, 20)
    assert small <= 1 < big and v.growth(1e6, big) > 0
    need = v.capital_needed()
    assert v.growth(need * 1.05) > 0 >= v.growth(need * .9)


# -- the volatility forecast -----------------------------------------------------------------------
def test_forecast_finds_the_speed_and_never_uses_the_running_period():
    v = VolForecast()
    days = random_days(3, 15, sd=.0002)
    for c in days:
        v.minute(c)
    # the made-up prices are equally lively all day, so compare the forecast with the plain average
    real = np.mean([1e8 * log(b.close / a.close) ** 2 for a, b in zip(days, days[1:]) if b.start - a.start == 60]) * 5
    assert .5 * real < v.speed() < 2 * real
    now = hours_for(date(2026, 12, 29)).open
    before = v.speed()
    v.minute(ClosedCandle("NIFTY", "1m", now, now + 60, 26000, 26500, 25900, 26400))   # one wild minute, period not finished
    assert v.speed() == pytest.approx(before, rel=.35) and not v._slots


def test_forecast_says_nothing_without_history_and_adds_up_over_the_day():
    assert VolForecast().move(at(10), at(11)) is None
    o = hours_for(DAY).open
    assert curve_between(o, o + 22500) == pytest.approx(CURVE.sum()) and curve_between(at(10), at(11)) + curve_between(at(11), at(12)) == pytest.approx(curve_between(at(10), at(12)))


# -- luck -------------------------------------------------------------------------------------------
def test_the_luckiest_of_many_useless_setups_is_not_called_skill():
    rng = np.random.default_rng(6)
    fooled = alone = 0
    for _ in range(300):
        best = max((rng.normal(0, 1, 60) for _ in range(9)), key=np.mean)
        alone += chance_real(best) > .95
        fooled += chance_real(best, 9) > .95
    assert alone > 60 and fooled < 25     # judged alone the best one often passes; judged fairly it hardly ever does
    assert chance_real(rng.normal(.5, 1, 100), 9) > .95 and chance_real([1.0] * 5) is None


def test_a_proven_setup_is_not_benched_by_an_ordinary_losing_run():
    s = Scoreboard(30, proven=("day_trend",))
    mild, bad = [2.9] * 7 + [-1.05] * 23, [2.9] * 2 + [-1.05] * 28
    for k, r in (("day_trend", mild), ("other", mild)):
        for x in r:
            s.record(k, "d", x)
    assert sum(mild) < 0 and s.benched("day_trend") is None and s.benched("other")
    for x in bad:
        s.record("day_trend", "d", x)
    assert s.benched("day_trend")


# -- the day-trend setup ------------------------------------------------------------------------------
def minutes(moves, start=26000.0):
    out, p, o = [], start, hours_for(DAY).open
    for k, m in enumerate(moves):
        out.append(ClosedCandle("NIFTY", "1m", o + 60 * k, o + 60 * k + 60, p, max(p, p + m), min(p, p + m), p + m))
        p += m
    return out


UP = ("up", "up", "sideways")


def test_day_trend_needs_a_trending_day_and_agreement():
    trending, choppy = minutes([3, -1] * 20), minutes([3, -3] * 20)
    now = trending[-1].end
    look = lambda c=trending, over=12.0, t=UP, now=now: DayTrend().look(now + 1, 26040, 25.0, over, t, c, now)  # noqa: E731
    i = look()
    assert i.side is Side.LONG and i.ratio == pytest.approx(3) and i.risk == pytest.approx(50) and i.tags["push"] > 0 and i.tags["first"]
    assert look(over=-12.0, t=("down", "sideways", "down")).side is Side.SHORT
    for bad in (look(c=choppy), look(over=2.0), look(over=-12.0), look(t=("up", "up", "down")), look(t=("up", "sideways", None)),
                look(now=at(9, 45)), look(now=at(14, 20))):
        assert bad is None


def test_day_trend_asks_once_per_candle_and_trades_once_a_day():
    r, c = DayTrend(), minutes([3, -1] * 20)
    now = c[-1].end
    assert r.look(now + 1, 26040, 25, 12, UP, c, now) and r.look(now + 2, 26040, 25, 12, UP, c, now) is None
    again = r.look(now + 301, 26040, 25, 12, UP, c, now + 300)
    assert again and not again.tags["first"]     # the scoreboard counts the day once
    r.traded = DAY
    assert r.look(now + 601, 26040, 25, 12, UP, c, now + 600) is None


# -- the desk -------------------------------------------------------------------------------------------
def desk(sd, trial=False, **kw):
    return Desk(Settings(), ModelOptions(.14), forecast=lambda s, a, b: sd, on_trial=lambda s: trial, **kw)


def go(d, strategy="order_flow", push=0.0):
    d.submit(Idea("NIFTY", Side.LONG, strategy, 26000, 25950, 26100, at(10), at(11), ("test",), 25, needs_touch=False, tags={"push": push}), at(10))
    d.on_minute("NIFTY", 26000, 26001, 25999, 26000, at(10), at(10, 1))
    return d


def test_desk_refuses_a_trade_that_is_worth_less_than_its_costs():
    d = go(desk(.0035))
    assert not d.open and "not worth it" in d.skipped
    d = go(desk(.0035), push=push_from(.6, 25))
    p = d.open[0]
    assert p.plan["average"] > 0 and not p.plan["trial"] and p.planned_loss <= 2000 and d.describe(p, 26000, at(10, 1))["plan"]["win"] > .2


def test_trial_trades_are_one_lot_and_have_their_own_daily_limit():
    d = go(desk(.0035, trial=True))
    p = d.open[0]
    assert p.plan["trial"] and p.lots == 1 and abs(p.contract.strike - 26000) <= 104
    d.on_minute("NIFTY", 26000, 26000, 25900, 25900, at(10, 1), at(10, 2))
    assert d.trades[0].trial and d._day_trial == d.trades[0].net < 0
    d._day_trial = -1900.0
    assert not go(d).open and "trial trades have used their limit for today" in d.skipped
    e = desk(.0035, trial=True)
    e.restore(d.trades, [], at(11))
    assert e._day_trial == pytest.approx(d.trades[0].net)


def test_real_money_never_takes_a_trial_or_an_oversized_bet():
    class Broker:
        def enter(self, p):
            raise AssertionError("must not be reached")

    assert not go(desk(.0035, trial=True, broker=Broker())).open
    d = desk(.0035, broker=Broker())
    d.cash = 4000.0       # enough for a cheap contract, too little to risk on it
    go(d, push=push_from(.56, 25))
    assert not d.open and any("too small for one lot" in k for k in d.skipped), d.skipped


def test_two_expiries_are_offered_and_the_older_rules_still_use_the_first():
    c = ModelOptions().chain("NIFTY", 26000, at(10))
    assert len({k.expiry for k in c}) == 2 and {k.expiry for k in nearest(c)} == {min(k.expiry for k in c)}
    assert len({k.expiry for k in ModelOptions().chain("TCS", 3000, at(10))}) == 1


# -- do stocks follow their orders? -------------------------------------------------------------------------
def row(s, price, push):
    return Row(s, s, "x", 1.0, price, 0, push, 0, 0, 0, 0, 0, 0, None, None, None, 0, 0, None)


def walk(effect, windows=120, stocks=20, seed=5):
    rng, t = np.random.default_rng(seed), OrderTest()
    t.beta = {f"S{k}": 1.0 + .02 * k for k in range(stocks)}
    price, nifty, now = {s: 1000.0 for s in t.beta}, 26000.0, 900.0 * 1000
    push = dict.fromkeys(t.beta, 0.0)
    for _ in range(windows + 1):
        market = rng.normal(0, .002)
        nifty *= 1 + market
        for s, b in t.beta.items():
            price[s] *= 1 + b * market + rng.normal(effect * np.sign(push[s]), 1.0) * 2 / 1000     # its average range is 2 rupees
            push[s] = rng.choice([-.3, 0, .3])
        t.look(now, nifty, [row(s, price[s], push[s]) for s in price], dict.fromkeys(price, 2.0))
        now += 900
    return t


def test_order_test_finds_a_real_effect_and_no_other():
    t = walk(.2)
    v = t.view()
    assert v["windows"] == 120 and v["real"] > .99 and v["average"] == pytest.approx(.2, abs=.06)
    assert t.push(2.0) == pytest.approx(2 * .2 / 1.04 / 2, rel=.4)
    n = walk(0.0)
    assert .01 < n.view()["real"] < .99 and abs(n.view()["average"]) < .06 and n.push(2.0) < .03


def test_order_test_learns_beta_and_survives_a_restart(tmp_path):
    nifty = random_days(8, 5)
    twice = [ClosedCandle("X", "1m", c.start, c.end, c.open, c.high, c.low, 100 * (c.close / 25000) ** 2) for c in nifty]
    t = OrderTest(tmp_path / "o.json")
    t.learn_beta({"NIFTY": nifty, "X": twice})
    assert t.beta["X"] == pytest.approx(2, abs=.05)
    for k in range(4):
        t.look(900.0 * (k + 1), 26000, [row(s, 100 + k, .5) for s in "ABC"], dict.fromkeys("ABC", 1.0))
    assert len(t.results) == 3 and OrderTest(tmp_path / "o.json").results == t.results
    t.drop()
    t.look(900.0 * 9, 26000, [row("A", 100, .5)], {"A": 1.0})
    assert len(t.results) == 3     # a gap in the data gives no result


def test_model_year_is_calendar_time():
    assert ModelOptions().years(0, YEAR) == 1
