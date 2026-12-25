from datetime import date

import pytest

from n50.config import Settings
from n50.market.clock import epoch
from n50.market.model import Side
from n50.signals.idea import Idea
from n50.trade.desk import Desk
from n50.trade.pricing import ModelOptions, monthly_expiry, weekly_expiry
from datetime import time as T

DAY = date(2026, 12, 28)


def at(h, m=0, s=0):
    return epoch(DAY, T(h, m, s))


def make(cfg=None, **kw):
    return Desk(cfg or Settings(), ModelOptions(0.14), **kw)


def idea(side=Side.LONG, touch=False, entry=25000.0, risk=30.0, reward=60.0, **kw):
    s = int(side)
    base = dict(symbol="NIFTY", side=side, strategy="failed_breakout", entry=entry, stop=entry - s * risk, target=entry + s * reward,
                created=at(10), expires=at(11), atr=20.0, needs_touch=touch)
    return Idea(**{**base, **kw})


def opened(d, i=None):
    d.submit(i or idea(), at(10))
    d.on_minute("NIFTY", 25000, 25001, 24999, 25000, at(10), at(10, 1))
    assert len(d.open) == 1, d.skipped
    return d


def test_stop_counts_first_when_one_candle_touches_both():
    d = opened(make())
    d.on_minute("NIFTY", 25000, 25100, 24900, 25090, at(10, 1), at(10, 2))
    assert d.trades[0].reason == "stop-loss" and d.trades[0].net < 0


def test_stop_hit_inside_a_candle_that_closes_in_profit():
    d = opened(make())
    d.on_minute("NIFTY", 25000, 25050, 24965, 25050, at(10, 1), at(10, 2))
    assert d.trades[0].reason == "stop-loss"


def test_gap_past_the_stop_fills_at_the_gap_price():
    d = opened(make())
    d.on_minute("NIFTY", 24900, 24910, 24890, 24905, at(10, 1), at(10, 2))
    assert d.trades[0].exit_spot == 24900 and d.trades[0].r < -3


def test_gap_past_the_target_earns_only_the_target():
    d = opened(make())
    d.on_minute("NIFTY", 25200, 25250, 25190, 25240, at(10, 1), at(10, 2))
    assert d.trades[0].reason == "target" and d.trades[0].exit_spot == 25060


def test_target_in_the_entry_candle_is_not_counted_for_touch_entries():
    d = make()
    d.submit(idea(touch=True), at(10))
    d.on_minute("NIFTY", 25020, 25070, 24995, 25040, at(10), at(10, 1))
    assert len(d.open) == 1 and not d.trades


def test_stop_in_the_entry_candle_is_counted():
    d = make()
    d.submit(idea(touch=True), at(10))
    d.on_minute("NIFTY", 25020, 25022, 24960, 25010, at(10), at(10, 1))
    assert d.trades[0].reason == "stop-loss"


def test_live_tick_exits_at_once_without_waiting_for_a_close():
    d = opened(make())
    d.on_tick("NIFTY", 24999, at(10, 1, 3))
    d.on_tick("NIFTY", 24969, at(10, 1, 4))
    assert d.trades[0].exit_ts == at(10, 1, 4)


def test_final_check_can_hold_back_an_entry():
    d = make(final_check=lambda s, side: False)
    d.submit(idea(touch=True), at(10))
    d.on_tick("NIFTY", 24999, at(10, 1))
    assert not d.open and d.waiting


def test_tight_stops_are_widened_to_one_average_range():
    d = make()
    i = idea(risk=8, reward=16)
    d.submit(i, at(10))
    assert i.risk == pytest.approx(20) and i.ratio == pytest.approx(2)


def test_risk_limit_and_capital_limit():
    for side in Side:
        d = opened(make(), idea(side))
        p = d.open[0]
        assert p.planned_loss <= 2000 and p.premium_in * p.qty <= 18000
        d.on_minute("NIFTY", 25000, 25001 + 30, 24999 - 30, 25000, at(10, 1), at(10, 2))
        assert -d.trades[0].net <= p.planned_loss * 1.05


def test_five_thousand_rupees_cannot_take_a_normal_nifty_trade():
    cfg = Settings()
    cfg.risk.capital = 5000
    d = make(cfg)
    d.submit(idea(), at(10))
    d.on_minute("NIFTY", 25000, 25001, 24999, 25000, at(10), at(10, 1))
    assert not d.open and any("option" in k or "too big" in k for k in d.skipped)


def test_day_limits_survive_a_restart():
    d = opened(make())
    d.on_minute("NIFTY", 25000, 25001, 24900, 24950, at(10, 1), at(10, 2))
    t = d.trades * 3
    e = make()
    e.restore(t, [], at(11))
    e.submit(idea(created=at(11), expires=at(12)), at(11))
    e.on_minute("NIFTY", 25000, 25001, 24999, 25000, at(11), at(11, 1))
    assert not e.open and set(e.skipped) & {"three losing trades today", "daily loss limit reached"}


def test_a_trade_cannot_push_the_day_past_its_limit():
    d = opened(make())
    d._day_net = -2600.0
    d.on_minute("NIFTY", 25000, 25001, 24969, 24970, at(10, 1), at(10, 2))
    d._day_losses = 1
    d.submit(idea(created=at(10, 5), expires=at(11)), at(10, 5))
    d.on_minute("NIFTY", 25000, 25001, 24999, 25000, at(10, 5), at(10, 6))
    assert d._day_net < -3500 and not d.open and "one lot is too big" in d.skipped


def test_everything_is_closed_before_the_end_of_the_day():
    d = opened(make())
    d.on_clock(at(15, 20))
    assert d.trades[0].reason == "time is up"


def test_exit_is_earlier_when_the_market_closed_earlier():
    d = make()
    t = epoch(date(2026, 9, 2), T(14))
    d.submit(idea(created=t, expires=t + 600), t)
    d.on_minute("NIFTY", 25000, 25001, 24999, 25000, t, t + 60)
    assert d.open[0].exit_by == epoch(date(2026, 9, 2), T(15, 10))


def test_paper_only_strategy_never_reaches_a_real_broker():
    class Never:
        def enter(self, p):
            raise AssertionError("order sent")
    d = make(broker=Never())
    d.submit(idea(paper_only=True), at(10))
    d.on_tick("NIFTY", 25000, at(10, 0, 5))
    assert "paper only" in d.skipped


def test_expiry_dates():
    assert weekly_expiry(date(2026, 12, 28)) == date(2026, 12, 29)
    assert monthly_expiry(date(2026, 12, 1)) == date(2026, 12, 29)
    now = epoch(date(2026, 12, 29), T(10))
    assert {c.expiry for c in ModelOptions().chain("NIFTY", 25000, now)} == {epoch(date(2027, 1, k), T(15, 30)) for k in (5, 12)}  # never today's
