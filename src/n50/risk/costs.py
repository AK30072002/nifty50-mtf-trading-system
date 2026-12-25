"""Groww's charges for NSE futures and options, from groww.in/pricing (December 2026)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Rates:
    brokerage: float     # rupees per executed order
    stt_sell: float
    stamp_buy: float
    exchange: float
    sebi: float
    ipft: float
    gst: float = 0.18


FUTURES = Rates(20, 0.0005, 0.00002, 0.0000173, 0.000001, 0.000001)
OPTIONS = Rates(20, 0.0015, 0.00003, 0.0003503, 0.000001, 0.000005)


def round_trip(buy: float, sell: float, qty: int, rates: Rates, orders: int = 2) -> float:
    """Total charges in rupees for buying at `buy` and selling at `sell`, in either order."""
    turnover = (buy + sell) * qty
    brokerage = rates.brokerage * orders
    exchange, sebi, ipft = rates.exchange * turnover, rates.sebi * turnover, rates.ipft * turnover
    return (brokerage + rates.stt_sell * sell * qty + rates.stamp_buy * buy * qty + exchange + sebi + ipft
            + rates.gst * (brokerage + exchange + sebi + ipft))
