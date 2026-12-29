import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from n50.app.engine import Engine
from n50.app.server import make_app
from n50.broker.sim import SimMarket
from n50.config import Settings, load_settings
from n50.store import CandleStore, Journal
from n50.trade.pricing import ModelOptions


@pytest.fixture(scope="module")
def eng(tmp_path_factory):
    sim = SimMarket(date(2026, 12, 28), nifty_days=25, stock_days=3)
    now = [0.0]
    path = tmp_path_factory.mktemp("j") / "journal.db"
    e = Engine(Settings(), ModelOptions(), Journal(path), day=date(2026, 12, 28), label="Demo: test", clock=lambda: now[0])
    e.path = path
    e.warm(sim.history())
    for n, batch in enumerate(sim.ticks(15)):  # one full day on this thread, no waiting
        now[0] = batch[0].ts
        for t in batch:
            e._tick(t)
        e._clock(now[0])
        if batch[0].ts >= 1798452000 + 86400 or n >= 1559:
            break
    e.view = e._build(now[0])
    e.start()
    yield e
    e.stop()


def test_a_whole_day_runs_without_errors(eng):
    assert not [x for x in eng.events if x["kind"] == "error"] and not eng.desk.open
    assert all(t.premium_in * t.qty <= 18000 and not t.strategy == "" for t in eng.desk.trades)


def test_journal_restores_the_same_trades(eng):
    assert [t.net for t in Journal(eng.path).trades("demo")] == [t.net for t in eng.desk.trades]


def test_page_is_local_only(eng):
    c = TestClient(make_app(eng, 8050), base_url="http://127.0.0.1:8050")
    assert c.get("/").status_code == 200 and c.get("/app.js").status_code == 200
    v = c.get("/api/state").json()
    assert v["mode"] == "demo" and len(v["stocks"]) == 50 and len(v["gate"]) == 6
    r = c.get("/api/symbol/M&M?tf=15m").json()
    assert len(r["timeframes"]) == 10
    assert c.get("/api/symbol/NOPE").status_code == 404
    assert c.get("/api/state", headers={"host": "evil.example"}).status_code == 403
    assert c.post("/api/stop").status_code == 403
    assert c.post("/api/stop", headers={"x-n50": "1"}).status_code == 200
    time.sleep(.6)
    assert eng.manual_halt


def test_csv_and_store_round_trip(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("Date,Open,High,Low,Close,Volume\n2025-01-02 09:15:00,1,2,0.5,1.5,10\n2025-01-02 09:16:00,1.5,2,1,1,5\n2025-01-02 16:00:00,9,9,9,9,1\n")
    c = CandleStore.from_csv(f, "NIFTY")
    assert len(c) == 2 and c[0].end - c[0].start == 60 and c[0].high == 2
    s = CandleStore(tmp_path)
    s.save("M&M", c)
    s.save("M&M", c)
    assert [k.start for k in s.load("M&M")] == [k.start for k in c]


def test_unknown_settings_are_refused(tmp_path):
    (tmp_path / "s.toml").write_text("[risk]\ncapitl = 5\n")
    with pytest.raises(ValueError):
        load_settings(tmp_path / "s.toml")
    assert load_settings("config/settings.toml").risk.capital == 50000


def test_recorded_ticks_replay_to_the_same_trades(tmp_path):
    """Recording a day and replaying it must give exactly the trades that were made live."""
    from n50.market.candles import CandleBuilder  # noqa: F401
    from n50.store import TickRecorder

    def engine(now):
        sim = SimMarket(date(2026, 12, 28), seed=3, nifty_days=20, stock_days=2)
        e = Engine(Settings(), ModelOptions(), Journal(":memory:"), day=date(2026, 12, 28), label="Demo", clock=lambda: now[0])
        e.warm(sim.history())
        return e, sim

    def feed(e, now, ticks):
        for t in ticks:
            now[0] = t.recv_ts
            e._tick(t)
            if now[0] != e._t_clock:
                e._t_clock = now[0]
                e._clock(now[0])

    rec, live = TickRecorder(tmp_path), []
    now = [0.0]
    a, sim = engine(now)
    for n, batch in enumerate(sim.ticks(15)):
        live += batch
        if n >= 1559:
            break
    feed(a, now, live)
    for t in live:
        rec.add(t)
    rec.close()
    now2 = [0.0]
    b, _ = engine(now2)
    feed(b, now2, TickRecorder.read(tmp_path / "ticks" / "2026-12-28.jsonl.gz"))
    assert a.desk.trades and [(t.contract, t.net) for t in a.desk.trades] == [(t.contract, t.net) for t in b.desk.trades]


def test_replay_command_runs_from_the_recording_to_the_summary(tmp_path, capsys):
    from n50 import cli
    from n50.store import CandleStore, TickRecorder

    sim = SimMarket(date(2026, 12, 28), seed=3, nifty_days=12, stock_days=2)
    store = CandleStore(tmp_path)
    for s, c in sim.history().items():
        store.save(s, c)
    rec = TickRecorder(tmp_path)
    for n, batch in enumerate(sim.ticks(60)):
        for t in batch:
            rec.add(t)
        if n >= 389:
            break
    rec.close()
    cli.replay(Settings(data_dir=tmp_path), type("A", (), dict(day="2026-12-28"))())
    out = capsys.readouterr().out
    assert "price updates replayed" in out and "after charges" in out


@pytest.mark.parametrize("strategy", ["momentum", "day_trend", "swing", "stock_block"])
def test_the_next_day_starts_with_every_kind_of_closed_trade(tmp_path, strategy):
    """29 December 2026: after the first closed momentum trade no new part of the test could start."""
    from dataclasses import asdict

    from n50.trade.desk import Trade

    j = Journal(tmp_path / "journal.db")
    ts = 1798522020.0
    j.trade("paper", asdict(Trade(1, "NIFTY", strategy, "SHORT", "NIFTY 25600 PE", 1, 65, ts, ts + 7600, 25315.0, 25181.9, 25330.0, 25182.0, 299.65, 401.65,
                           106.0, 6524.0, 4.9, "target", 4.9, 0.0, "2026-12-29", False, "33% of the last hour's ground was progress down; left the range")))
    now = [ts + 72000]
    e = Engine(Settings(), ModelOptions(), Journal(tmp_path / "journal.db"), day=date(2026, 12, 30), label="Paper", clock=lambda: now[0])
    e.restore(now[0])
    assert [t.net for t in e.desk.trades] == [6524.0]
    if strategy == "momentum":
        assert e.momentum.done == {(date(2026, 12, 29), "fast")}
