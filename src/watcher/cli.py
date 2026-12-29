"""watch: reads the journal that the test has published, public candles and the news, and writes the notes."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import archive, cases, news, notes


def main() -> None:
    p = argparse.ArgumentParser(prog="watch", description=__doc__)
    p.add_argument("--results", type=Path, required=True, help="folder with journal.db and test.json of the test")
    p.add_argument("--out", type=Path, required=True, help="folder for the notes; what is there is carried on")
    p.add_argument("--offline", action="store_true", help="no candles and no news from outside")
    x = p.parse_args()
    now, at, wrong = time.time(), x.out / "data" / "archive.json.gz", []
    if not (x.results / "journal.db").exists():
        print("The test has not begun, so there is nothing to write yet.")
        return
    a = archive.load(at)
    archive.add_journal(a, x.results / "journal.db", json.loads((x.results / "test.json").read_text())["test"])
    if not a["began"]:
        print("The journal is still empty.")
        return
    if not x.offline:
        wrong = archive.add_candles(a, now) + archive.add_vix(a, now) + news.add(a, now)
    cs, charts, orders = cases.build(a, news.everything(a), now)
    notes.write(a, cs, charts, orders, x.out, now, wrong)
    archive.save(a, at)
    print(f"{len(cs)} signals, {sum(c.account for c in cs)} paper trades, {len(a['news'])} headlines, {len(a['calendar'])} planned events. Not read: {'; '.join(wrong) or 'nothing'}.")


if __name__ == "__main__":
    main()
