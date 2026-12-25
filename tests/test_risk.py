import numpy as np
import pytest
from helpers import random_days

from n50.config import Gate, Settings
from n50.research.backtest import run
from n50.research.study import coin_flip, tradeoff
from n50.risk.costs import FUTURES, OPTIONS, round_trip
from n50.risk.gate import LivePermit, evaluate, issue
from n50.risk.probability import path_odds, wilson


def test_charges_against_hand_sums():
    # Buy 160, sell 204, 65 units. Worked line by line from Groww's price list.
    t = 364 * 65
    ex, sebi, ipft = t * .0003503, t * .000001, t * .000005
    want = 40 + 204 * 65 * .0015 + 160 * 65 * .00003 + ex + sebi + ipft + .18 * (40 + ex + sebi + ipft)
    assert round_trip(160, 204, 65, OPTIONS) == pytest.approx(want)
    assert 950 < round_trip(26000, 26000, 65, FUTURES) < 1050  # about ₹1,000, or 15 points a lot


def test_random_odds_follow_distance():
    r = np.random.default_rng(1).normal(0, .0003, 400)
    o = path_odds(r, 25000, 1, 24990, 25020, 300)
    assert o.target == pytest.approx(1 / 3, abs=.06) and o.target + o.stop + o.neither == pytest.approx(1)


def test_win_rate_range():
    lo, hi = wilson(9, 10)
    assert lo < .60 and hi > .97  # nine out of ten proves very little


GOOD = [dict(net=100.0, day=f"d{i % 40}", paper_only=False) for i in range(57)] + [dict(net=-200.0, day="d1", paper_only=False)] * 3


def test_live_lock_needs_every_line():
    ok = evaluate(GOOD, 20000, Gate())
    assert all(c.passed for c in ok)
    assert isinstance(issue(ok, True), LivePermit)
    with pytest.raises(PermissionError):
        issue(ok, False)
    for bad in (GOOD[:40], GOOD[:50] + GOOD[-3:] * 3, [dict(x, day="d1") for x in GOOD], [dict(x, paper_only=True) for x in GOOD], []):
        with pytest.raises(PermissionError):
            issue(evaluate(bad, 20000, Gate()), True)


def test_high_win_rate_with_big_losses_does_not_unlock():
    t = [dict(net=20.0, day=f"d{i}", paper_only=False) for i in range(95)] + [dict(net=-900.0, day="d1", paper_only=False)] * 5
    c = {x.name: x.passed for x in evaluate(t, 20000, Gate())}
    assert c["Winning trades"] and not c["Profit earned per ₹1 lost"]


def test_permit_cannot_be_forged():
    with pytest.raises(PermissionError):
        LivePermit(object())


def test_random_prices_show_no_profit():
    """If this ever fails, something in the signals can see the future."""
    trades = [t for seed in (21, 22, 23) for t in run(random_days(seed, 150), Settings()).trades]
    r = np.array([t.r for t in trades])
    assert len(r) > 600
    assert abs(r.mean()) < 3.3 * r.std() / np.sqrt(len(r))
    assert np.mean([t.net for t in trades]) < 150


def test_smaller_targets_win_more_often_but_do_not_earn_more():
    c = random_days(31, 150)
    ideas = run(c, Settings()).ideas
    rows = {r.target_r: r for r in tradeoff(c, ideas)}
    assert rows[.1].win_rate < .9 or rows[.1].net_r < 0
    assert rows[.25].win_rate > rows[1.0].win_rate > rows[2.0].win_rate
    assert all(r.net_r < 0.1 for r in rows.values())
    assert len(coin_flip(c, ideas)) == len(ideas)
