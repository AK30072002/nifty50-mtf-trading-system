"""Paper trading on a computer without a screen, such as GitHub's, for a number of market days.

What must be remembered between two computers (the journal and what the live tests have learned) travels through the branch `results`,
together with a short report. Prices are not stored there. The question whether a trade may stay overnight comes to you as a GitHub issue,
and only the owner's own comment counts.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import subprocess
import time
from collections import Counter
from datetime import date
from datetime import time as clock
from pathlib import Path

import requests

from .market.clock import epoch, is_trading_day, ist_date, to_ist
from .store import Journal

log = logging.getLogger(__name__)
KEPT = ("journal.db", "live-odds.json", "order-test.json", "test.json")
YES, NO = {"yes", "y", "hold", "ok"}, {"no", "n", "close"}
NOON, LATEST, SHIFT, DONE = clock(12, 20), clock(12, 0), clock(8, 50), clock(15, 36)


def git(*a, **k) -> str:
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True, **k).stdout.strip()


def fetch(test: str, folder: Path) -> bool:
    """Takes over the test with this name from the branch `results`. False if it is new."""
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(5):
        try:
            if git("ls-remote", "--heads", "origin", "results"):                 # an error here must never look like "nothing there"
                git("fetch", "--depth=1", "origin", "results")
                names = git("ls-tree", "--name-only", "FETCH_HEAD").split()
                if "test.json" in names and json.loads(git("show", "FETCH_HEAD:test.json"))["test"] == test:
                    for f in KEPT:
                        if f in names:
                            raw = subprocess.run(["git", "show", f"FETCH_HEAD:{f}"], check=True, capture_output=True).stdout
                            (folder / f).write_bytes(raw)
                    return True
            (folder / "test.json").write_text(json.dumps({"test": test}))
            return False
        except subprocess.CalledProcessError as x:
            print("GitHub did not answer:", x.stderr if isinstance(x.stderr, str) else "", flush=True)
            time.sleep(5 * 2 ** n)
    raise ValueError("the state of the test could not be read from GitHub; nothing was changed")


def publish(folder: Path, text: str, tries: int = 4) -> bool:
    """One commit with the report and what is needed to carry on. It replaces the one before."""
    out = folder / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "README.md").write_text(text, encoding="utf-8")
    try:
        if (folder / "journal.db").exists():
            (out / "journal.db").unlink(missing_ok=True)
            a, b = sqlite3.connect(folder / "journal.db"), sqlite3.connect(out / "journal.db")
            with b:
                a.backup(b)
            b.execute("PRAGMA journal_mode=DELETE")
            a.close()
            b.close()
        for f in KEPT[1:]:
            if (folder / f).exists():
                (out / f).write_bytes((folder / f).read_bytes())
        rows = "".join(f"100644 blob {git('hash-object', '-w', str((out / f).resolve()))}\t{f}\n" for f in ("README.md", *KEPT) if (out / f).exists())
        c = git("commit-tree", git("mktree", input=rows), "-m", f"Report {to_ist(time.time()):%d %b %H:%M}")
    except (subprocess.CalledProcessError, sqlite3.Error, OSError) as x:
        print("The report could not be made:", type(x).__name__, flush=True)
        return False
    for n in range(tries):
        try:
            git("push", "-f", "origin", f"{c}:refs/heads/results")
            return True
        except subprocess.CalledProcessError:
            if n < tries - 1:
                time.sleep(5 * 2 ** n)
    print("The report could not be sent to GitHub.", flush=True)
    return False


def rupees(x: float, sign: bool = True) -> str:
    return ("+" if x > 0 and sign else "−" if x < 0 else "") + f"₹{abs(x):,.0f}"


def report(j: Journal, capital: float, first: date, last: date, view: dict | None = None) -> str:
    """How the account stands, in Markdown."""
    ts = j.trades("paper")
    real = [t for t in ts if not t.paper_only]
    net = sum(t.net for t in ts)
    out = ["# NIFTY and the 50 stocks: live paper test", "", f"{first:%d %b} to {last:%d %b %Y}, market hours. Written {to_ist(time.time()):%d %b %H:%M}, India time. Paper money only.", "",
           f"- The account went from {rupees(capital, False)} to {rupees(capital + net, False)}: {rupees(net)} in {len(ts)} trades, {sum(t.win for t in ts)} won.",
           f"- Costs: {rupees(sum(t.costs for t in ts), False)}."]
    if view:
        out += [f"- Now: {view['steps']}" for _ in (1,) if view.get("steps")] + [f"- Open: {p['contract']}, {p['strategy']}, {rupees(p['net'])}" for p in view.get("open", [])]
        out += [f"- Trading is stopped: {view['halted']}" for _ in (1,) if view.get("halted")]
    if real:
        out += ["", "| Setup | Trades | Won | Costs | Result |", "|---|---:|---:|---:|---:|"]
        for s, _ in Counter(t.strategy for t in real).most_common():
            x = [t for t in real if t.strategy == s]
            out.append(f"| {s} | {len(x)} | {sum(t.win for t in x)} | {rupees(sum(t.costs for t in x), False)} | {rupees(sum(t.net for t in x))} |")
        out += ["", "| In | Out | Setup | Contract | Why | Closed by | Result |", "|---|---|---|---|---|---|---:|"]
        out += [f"| {to_ist(t.entry_ts):%d %b %H:%M} | {to_ist(t.exit_ts):%d %b %H:%M} | {t.strategy} | {t.contract} | {t.why.replace('|', '/')} | {t.reason} | {rupees(t.net)} |" for t in reversed(real)]
    scored: dict[str, list[float]] = {}
    for s, _, r in j.scores("paper"):
        scored.setdefault(s, []).append(r)
    if scored:
        out += ["", "All signals, taken or not, in stop distances after costs:", "", "| Setup | Signals | Average |", "|---|---:|---:|"] + [f"| {s} | {len(r)} | {sum(r) / len(r):+.2f} |" for s, r in sorted(scored.items())]
    return "\n".join([*out, "", "One week cannot prove a system. This is not financial advice.", ""])


class Asker:
    """Asks the owner of the repository whether a trade may stay overnight, through an issue."""

    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.owner, self.url = repo.split("/")[0], f"{api}/repos/{repo}/issues"
        self.head = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        self.open: dict | None = None          # the trade, the number of the issue and the answer so far
        self._next = 0.0

    def _call(self, how: str, url: str, **body):
        r = requests.request(how, url, headers=self.head, json=body or None, timeout=15)
        r.raise_for_status()
        return r.json()

    def look(self, e, now: float) -> None:
        """Called every second. Any fault here means no answer, and without an answer the trade is closed."""
        if now < self._next:
            return
        q, o = e.hold_ask, self.open
        try:
            if o and now >= o["until"] + 15:
                held = any(p.id == o["id"] for p in e.desk.open)
                self.open = None
                self._call("POST", f"{self.url}/{o['number']}/comments", body="Held overnight, as you said." if held else "Closed at 3:20 PM." if not o["yes"] else "Closed: the reason to hold was gone.")
                self._call("PATCH", f"{self.url}/{o['number']}", state="closed")
                return
            if q and (o is None or o["id"] != q["id"]):
                made = self._call("POST", self.url, title=f"Hold {q['contract']} overnight? Answer before 3:20 PM", body=self.text(q))
                self.open = o = dict(id=q["id"], until=q["until"], number=made["number"], yes=None)
                e.tell(lambda: e._event("hold", {"contract": q["contract"], "why": f"asked in issue {made['number']}"}))
            if o is None:
                return
            self._next = now + 8
            for c in self._call("GET", f"{self.url}/{o['number']}/comments?per_page=100"):
                w = "".join(x if x.isalpha() else " " for x in c["body"].lower()).split()
                if c["user"]["login"] == self.owner and w and w[0] in YES | NO:
                    o["yes"] = w[0] in YES
            if o["yes"] is not None and e.hold_ask and e.hold_ask["id"] == o["id"]:
                e.ask(lambda: e.answer_hold(o["id"], o["yes"]))
        except Exception as x:  # noqa: BLE001
            self._next = now + 15
            log.warning("overnight question: %s", type(x).__name__)

    def text(self, q: dict) -> str:
        news = "".join(f"\n- News against it: {x}" for x in q["bad_news"])
        return (f"@{self.owner}, this paper trade is ahead and its trend is still going.\n\n- Trade: {q['contract']}, {q['lots']} lots, now {rupees(q['net'])}\n"
                f"- NIFTY: {q['spot']:,.0f}, target {q['to_go']} points away\n- Trend: 15m {q['trends']['15m']}, 1h {q['trends']['1h']}, 4h {q['trends']['4h']}\n"
                f"- It would stay until 3:20 PM on {q['next_day']}. The option ends on {q['expiry']}{news}\n\n"
                "Bad news overnight can open the market far beyond the stop, so the loss can be larger than planned.\n\n"
                "**Write a comment: `yes` to hold, `no` to close.** Without your answer it is closed at 3:20 PM. Only your own comment counts.")


def keep(e, until: float, asker: Asker | None, send, every: float = 900.0) -> None:
    sent = time.time() - every + 60
    while (now := time.time()) < until:
        if asker:
            asker.look(e, now)
        if now - sent >= every:
            sent = now
            send(e.view)
        time.sleep(1)


def hours(now: float, first: date, last: date) -> float | None:
    """When this computer should stop, or None if there is nothing to do. A day is cut in two, because GitHub ends a job after six hours."""
    d = ist_date(now)
    if not (first <= d <= last and is_trading_day(d)) or now >= epoch(d, DONE):
        return None
    return epoch(d, NOON) if now < epoch(d, LATEST) else epoch(d, DONE)


def rehearse(cfg, a, run) -> None:
    """The whole programme for a minute and a half, also when the market is closed. Nothing is kept."""
    began = time.time()

    def look(e) -> None:
        print(f"History read and signals ready after {time.time() - began:.0f} seconds", flush=True)
        keep(e, time.time() + a.rehearse, None, lambda view: None)
        v = e.view
        print("Status:", {k: s for k, s in v.get("status", {}).items()}, "| stopped:", v.get("halted"), "| option chain:", "read" if v.get("chain") else "missing")
        bad = [x for x in v.get("events", []) if x.get("kind") == "error"]
        print("Errors:", bad or "none", flush=True)
        feed = v.get("status", {}).get("Upstox live feed", "connected")
        if bad or not feed.startswith(("connected", "quotes")):
            raise ValueError("the rehearsal had errors")
    run(cfg, a, keep=look)


def week(cfg, a, run) -> None:
    if a.rehearse:
        return rehearse(cfg, a, run)
    first, last = date.fromisoformat(a.first), date.fromisoformat(a.last)
    until = hours(time.time(), first, last)
    over = lambda: hours(time.time() + 60, first, last) is None  # noqa: E731
    say = lambda x: Path(os.environ["GITHUB_OUTPUT"]).open("a").write(f"again={x}\n") if os.environ.get("GITHUB_OUTPUT") else None  # noqa: E731
    if until is None:
        print("Nothing to do: the market is closed, or the test does not cover this day.")
        return
    print("Carrying on with" if fetch(a.test, cfg.data_dir) else "Beginning", a.test, flush=True)
    say("yes")
    start = epoch(ist_date(time.time()), SHIFT)
    if time.time() < start:
        print("Waiting until 8:50 AM", flush=True)
        time.sleep(start - time.time())
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    asker = Asker(repo, token, os.environ.get("GITHUB_API_URL", "https://api.github.com")) if repo and token else None
    write = lambda view=None: publish(cfg.data_dir, report(Journal(cfg.data_dir / "journal.db"), cfg.risk.capital, first, last, view))  # noqa: E731
    run(cfg, a, keep=lambda e: keep(e, until, asker, write))
    write()
    if over():
        say("no")
