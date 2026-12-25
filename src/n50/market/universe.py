"""NIFTY 50 membership by date, with weights and sectors.

Weights are a December 2026 snapshot. Refresh data/nifty50.csv after each index review.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from importlib.resources import files


@dataclass(frozen=True, slots=True)
class Member:
    symbol: str
    name: str
    sector: str
    weight: float  # percent


def members(on: date) -> list[Member]:
    out = []
    with (files("n50") / "data" / "nifty50.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="|"):
            if r["from"] and on < date.fromisoformat(r["from"]):
                continue
            if r["to"] and on > date.fromisoformat(r["to"]):
                continue
            out.append(Member(r["symbol"], r["name"], r["sector"], float(r["weight"])))
    total = sum(m.weight for m in out)
    return [Member(m.symbol, m.name, m.sector, 100 * m.weight / total) for m in out]
