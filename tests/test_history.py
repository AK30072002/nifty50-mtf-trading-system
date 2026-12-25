from datetime import date, time

import pytest
from helpers import random_days

from n50.config import Settings
from n50.market.clock import epoch, to_ist
from n50.market.model import ClosedCandle, Side
from n50.research.backtest import run
from n50.research.history import BreadthHistory, VixOptions, blocks, read_minutes
from n50.trade.pricing import ModelOptions


def write(tmp_path, name, rows):
    f = tmp_path / name
    f.write_text("\n".join(rows) + "\n")
    return f


def test_minute_labels_are_not_mixed_up(tmp_path):
    f = write(tmp_path, "a.txt", ["NIFTY,20210405,09:08,1,1,1,1,0,0", "NIFTY,20210405,09:16,10,12,9,11,0,0", "NIFTY,20210405,15:30,10,12,9,11,0,0",
                                  "NIFTY,20210405,15:32,1,1,1,1", "damaged,line", "NIFTY,20210405,09:17,10,9,12,11"])
    end = read_minutes([f], "NIFTY", "end")
    assert [to_ist(c.start).strftime("%H:%M") for c in end] == ["09:15", "15:29"]
    assert to_ist(read_minutes([f], "NIFTY", "start")[0].start).strftime("%H:%M") == "09:16"
    with pytest.raises(ValueError):
        read_minutes([f], "NIFTY", "middle")


def test_duplicate_minutes_count_once(tmp_path):
    a = write(tmp_path, "a.txt", ["NIFTY,20210405,09:16,10,12,9,11"])
    b = write(tmp_path, "b.txt", ["NIFTY,20210405,09:16,10.05,12,9,11"])
    assert [c.open for c in read_minutes([a, b], "NIFTY")] == [10]


def test_blocks_cover_every_day_once_and_scale_only_the_level():
    c = random_days(1, 20, px=6000)
    got = list(blocks(c, days=5, warm_days=10, level=26000))
    assert len(got) == 2
    cut, part = got[0]
    assert next(k for k in part if k.start == cut).open == pytest.approx(26000)
    raw = {k.start: k for k in c}
    k = part[100]
    assert (k.high - k.low) / k.open == pytest.approx((raw[k.start].high - raw[k.start].low) / raw[k.start].open)
    assert got[1][0] > got[0][1][-1].start


def test_vix_prices_use_only_what_was_known():
    t = epoch(date(2021, 4, 5), time(9, 15))
    vix = [ClosedCandle("VIX", "1m", t + 60 * i, t + 60 * i + 60, 20 + i, 20 + i, 20 + i, 20 + i) for i in range(3)]
    o = VixOptions(vix, ratio=1.0)
    assert o.vol("NIFTY", t + 59) == ModelOptions().iv  # the first minute has not closed yet
    assert o.vol("NIFTY", t + 60) == pytest.approx(.20) and o.vol("NIFTY", t + 119) == pytest.approx(.20)
    assert o.vol("NIFTY", t + 120) == pytest.approx(.21)


def test_past_breadth_blocks_and_is_never_early():
    b = BreadthHistory([100, 160], [.6, .1], [.1, .7], [.9, .9], [.4, .4])
    b.at(130)
    assert b.allows(Side.LONG)[0] and not b.allows(Side.SHORT)[0]
    b.at(160)
    assert not b.allows(Side.LONG)[0] and b.allows(Side.SHORT)[0]
    b.at(5000)
    assert b.allows(Side.LONG)[0]  # stale reading: the check is not available


def test_target_sizes_can_be_changed_per_strategy():
    c = random_days(4, 60)
    base = run(c, Settings(strategies=("value_area_break",)))
    wide = run(c, Settings(strategies=("value_area_break",), rewards={"value_area_break": 20.0}))
    assert base.ideas and [i.stop for i in base.ideas] == [i.stop for i in wide.ideas]
    assert all(i.ratio == pytest.approx(20) for i in wide.ideas)
