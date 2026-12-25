from datetime import date

import pytest
from helpers import random_days

from n50.market.candles import CandleBuilder
from n50.market.clock import hours_for, is_trading_day, to_ist
from n50.market.model import ClosedCandle, RunningCandle, RunningCandleError, Tick, require_closed
from n50.signals.pipeline import SymbolPipeline
from n50.signals.timeframe import TimeframeEngine


def hm(ts):
    return to_ist(ts).strftime("%H:%M")


def test_market_hours_follow_the_date():
    assert hm(hours_for(date(2025, 6, 3)).fno_close) == "15:30"
    old, new = hours_for(date(2026, 12, 4)), hours_for(date(2026, 12, 7))
    assert (hm(old.cash_close), hm(old.fno_close)) == ("15:15", "15:40")
    assert (hm(new.cash_close), hm(new.auction_end), hm(new.fno_close), hm(new.expiring_close)) == ("15:30", "15:40", "15:45", "15:30")
    assert not is_trading_day(date(2026, 12, 25)) and is_trading_day(date(2026, 12, 28))


def test_running_candle_is_refused_by_trading_logic():
    r = RunningCandle("NIFTY", "5m", 0, 300, 1, 2, 0.5, 1.5)
    with pytest.raises(RunningCandleError):
        require_closed(r)
    with pytest.raises(RunningCandleError):
        TimeframeEngine("NIFTY", "5m").on_close(r)


def test_a_late_tick_never_changes_a_closed_candle():
    o = hours_for(date(2026, 12, 28)).open
    b = CandleBuilder("NIFTY")
    b.on_tick(Tick("NIFTY", o + 5, 100))
    closed = b.on_tick(Tick("NIFTY", o + 61, 101))
    assert [c.tf for c in closed] == ["1m"] and closed[0].high == 100
    assert b.on_tick(Tick("NIFTY", o + 59, 500)) == []
    assert b.late_ticks == 1 and closed[0].high == 100 and b.running["1m"].high == 101


def test_ticks_and_minutes_build_the_same_candles():
    mins = random_days(3, 3)
    a, b = CandleBuilder("NIFTY"), CandleBuilder("NIFTY")
    from_minutes, from_ticks = [], []
    for c in mins:
        from_minutes += a.on_minute(c)
        for k, p in enumerate((c.open, c.high, c.low, c.close)):
            from_ticks += b.on_tick(Tick("NIFTY", c.start + 14 * k + 1, p))
        from_ticks += b.on_clock(c.end + 2)
    key = lambda c: (c.tf, c.start, c.end, c.open, c.high, c.low, c.close)  # noqa: E731
    assert sorted(map(key, from_minutes)) == sorted(map(key, from_ticks))


def test_signals_never_repaint():
    """What was published by minute N must not depend on anything after minute N."""
    mins = random_days(11, 30)
    full, log = SymbolPipeline("NIFTY"), []
    for c in mins:
        ideas = full.minute(c)
        log.append((dict(full.signals()), [(i.strategy, i.side, i.entry, i.stop, i.target) for i in ideas]))
    for cut in (4000, 7777, 10000):
        p = SymbolPipeline("NIFTY")
        for c in mins[:cut]:
            ideas = p.minute(c)
        assert p.signals() == log[cut - 1][0]
        assert [(i.strategy, i.side, i.entry, i.stop, i.target) for i in ideas] == log[cut - 1][1]


def test_preview_of_running_candle_changes_nothing():
    mins = random_days(5, 10)
    a, b = SymbolPipeline("NIFTY"), SymbolPipeline("NIFTY")
    for c in mins:
        a.minute(c)
        b.minute(c)
        b.previews()
    assert a.signals() == b.signals()


def test_each_timeframe_has_its_own_output():
    p = SymbolPipeline("NIFTY")
    for c in random_days(2, 40):
        p.minute(c)
    s = p.signals()
    assert set(s) == {"1m", "3m", "5m", "10m", "15m", "30m", "1h", "4h", "1D", "1W"}
    assert all(s[k].tf == k for k in s)
    assert isinstance(s["5m"], object) and len({(x.trend, x.status, x.stop) for x in s.values()}) > 3


def test_smaller_timeframes_confirm_the_larger_setup():
    p, ideas = SymbolPipeline("NIFTY", strategies=("mtf",)), []
    for c in random_days(1, 250):
        ideas += p.minute(c)
    assert len(ideas) > 10
    for i in ideas:
        text = " | ".join(i.reasons)
        assert i.reasons[0].startswith(("1h swept", "30m swept"))
        assert "body closed through" in text and i.reasons[-1].startswith("5m")
        assert i.ratio >= 2.0 and i.needs_touch
