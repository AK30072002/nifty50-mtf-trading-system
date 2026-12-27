import json
import subprocess
import threading
import time as t
from datetime import date, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_steps import DAY, held  # noqa: F401

from n50 import week
from n50.market.clock import epoch
from n50.store import Journal


def test_a_day_is_cut_in_two_and_closed_days_are_left_alone():
    a, b = date(2026, 12, 28), date(2027, 1, 1)
    at = lambda d, h, m: week.hours(epoch(d, time(h, m)), a, b)  # noqa: E731
    assert at(a, 7, 47) == at(a, 11, 59) == epoch(a, time(12, 20)) and at(a, 12, 21) == epoch(a, time(15, 36)) and at(a, 15, 37) is None
    assert at(date(2026, 12, 27), 10, 0) is None and at(date(2027, 1, 4), 10, 0) is None and at(b, 10, 0)


def test_the_state_travels_through_the_results_branch(tmp_path, monkeypatch):
    git = lambda at, *a: subprocess.run(["git", *a], cwd=at, check=True, capture_output=True, text=True).stdout  # noqa: E731
    git(tmp_path, "init", "-q", "--bare", "hub")
    for k in ("one", "two"):
        git(tmp_path, "clone", "-q", "hub", k)
        git(tmp_path / k, "config", "user.name", "x")
        git(tmp_path / k, "config", "user.email", "x@x")
    monkeypatch.chdir(tmp_path / "one")
    here = tmp_path / "one" / "data"
    assert week.fetch("w", here) is False
    j = Journal(here / "journal.db")
    j.score("paper", "swing", "2026-12-28", 1.5)
    (here / "live-odds.json").write_text("{}")
    assert week.publish(here, week.report(j, 50_000, DAY, DAY, {"steps": "sideways", "open": [], "halted": None}))
    monkeypatch.chdir(tmp_path / "two")
    there = tmp_path / "two" / "data"
    assert week.fetch("another", tmp_path / "x") is False and week.fetch("w", there) is True
    assert Journal(there / "journal.db").scores("paper") == [("swing", "2026-12-28", 1.5)] and (there / "live-odds.json").read_text() == "{}"
    text = git(tmp_path / "two", "show", "FETCH_HEAD:README.md")
    assert "₹50,000 to ₹50,000" in text and "| swing | 1 | +1.50 |" in text and "Now: sideways" in text


@pytest.fixture
def github():
    """A stand-in for GitHub's issues."""
    said, made, closed = [], [], []

    class H(BaseHTTPRequestHandler):
        def _do(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else {}
            if self.command == "POST" and self.path == "/repos/me/x/issues":
                made.append(body)
                r = {"number": 7}
            elif self.command == "POST":
                said.append({"user": {"login": "github-actions[bot]"}, "body": body["body"]})
                r = {}
            elif self.command == "PATCH":
                closed.append(body)
                r = {}
            else:
                r = said
            out = json.dumps(r).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        do_GET = do_POST = do_PATCH = _do

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", said, made, closed
    s.shutdown()


def test_only_the_owner_can_hold_a_trade_overnight(held, github):  # noqa: F811
    (e, now), (api, said, made, closed) = held, github
    q, ask = week.Asker("me/x", "secret", api), lambda s: epoch(DAY, time(15, 5)) + s
    e._ask_to_hold(now[0])
    e.start()
    try:
        q.look(e, ask(0))
        q.look(e, ask(9))
        assert len(made) == 1 and "Without your answer it is closed" in made[0]["body"] and "@me" in made[0]["body"] and e.hold_ask
        said.append({"user": {"login": "stranger"}, "body": "yes"})
        q.look(e, ask(18))
        assert e.hold_ask and not e.desk.open[0].plan.get("nights")                      # somebody else's yes means nothing
        said.append({"user": {"login": "me"}, "body": "Yes, hold it"})
        q.look(e, ask(27))
        t.sleep(.3)
        assert e.hold_ask is None and e.desk.open[0].plan["nights"] == 1
        q.look(e, epoch(DAY, time(15, 20)) + 20)
        assert said[-1]["body"].startswith("Held overnight") and closed == [{"state": "closed"}] and q.open is None
    finally:
        e.stop()


def test_a_fault_of_github_means_no_answer(held):  # noqa: F811
    e, now = held
    e._ask_to_hold(now[0])
    q = week.Asker("me/x", "secret", "http://127.0.0.1:9")
    q.look(e, now[0])
    assert e.hold_ask and q.open is None


def test_a_whole_day_from_start_to_the_last_report(tmp_path, monkeypatch, held):  # noqa: F811
    """week() with the clock moved: it waits, trades with the state it was given, sends reports and says whether the day goes on."""
    from types import SimpleNamespace

    from n50.config import Settings
    e, _ = held
    sent, out = [], tmp_path / "gh"
    now = [epoch(DAY, time(8, 0))]
    monkeypatch.setattr(week, "time", SimpleNamespace(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + max(s, 60))))
    monkeypatch.setattr(week, "fetch", lambda test, folder: folder.mkdir(parents=True, exist_ok=True) or False)
    monkeypatch.setattr(week, "publish", lambda folder, text: sent.append((now[0], text)))
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    a = SimpleNamespace(test="w", first="2026-12-28", last="2027-01-01", rehearse=0)
    run = lambda cfg, a, keep: keep(e)  # noqa: E731
    cfg = Settings(data_dir=tmp_path / "d")
    week.week(cfg, a, run)
    assert now[0] >= epoch(DAY, time(12, 20)) and sent[0][0] >= epoch(DAY, time(8, 50)) and 12 <= len(sent) <= 16 and out.read_text() == "again=yes\n"
    week.week(cfg, a, run)
    assert now[0] >= epoch(DAY, time(15, 36)) and out.read_text().endswith("again=yes\nagain=no\n")
    n = len(sent)
    week.week(cfg, a, run)
    assert len(sent) == n                                                                 # the day is over


def test_the_rehearsal_reports_errors(held):  # noqa: F811
    from types import SimpleNamespace
    e, _ = held
    a = SimpleNamespace(rehearse=.1)
    e.view = {"status": {}, "events": []}
    week.week(None, a, lambda cfg, a, keep: keep(e))
    e.view = {"events": [{"kind": "error", "why": "x"}]}
    with pytest.raises(ValueError):
        week.week(None, a, lambda cfg, a, keep: keep(e))
