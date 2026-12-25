"""Exchange calendar with dated market hours.

NSE changed its closing hours twice in 2026, so hours depend on the date:
  until 31 Jul 2026   cash and F&O close 15:30
  3 Aug to 4 Dec 2026 F&O stocks trade to 15:15, auction to 15:35, F&O closes 15:40
  from 7 Dec 2026     cash 15:30, auction to 15:40, F&O 15:45, expiring index contracts 15:30
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache

IST = timezone(timedelta(hours=5, minutes=30))
_DAY = 86400
_IST_OFFSET = 19800

HOLIDAYS: frozenset[date] = frozenset(
    date.fromisoformat(d)
    for d in (
        # 2026
        "2026-01-15", "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
        "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14", "2026-10-02",
        "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25",
        # 2027, NSE circular NSE/CMTR/78111
        "2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14", "2027-04-15",
        "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29",
    )
)
SPECIAL_OPEN: frozenset[date] = frozenset({date(2026, 2, 1)})  # Union Budget Sunday
HOLIDAYS_KNOWN_FOR = frozenset({2026, 2027})


@dataclass(frozen=True, slots=True)
class Hours:
    open: int
    cash_close: int
    auction_end: int
    fno_close: int
    expiring_close: int


def to_ist(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, IST)


def ist_date(ts: float) -> date:
    return date.fromordinal(719163 + int((ts + _IST_OFFSET) // _DAY))


def epoch(d: date, t: time) -> int:
    return int(datetime.combine(d, t, IST).timestamp())


def is_trading_day(d: date) -> bool:
    if d in SPECIAL_OPEN:
        return True
    return d.weekday() < 5 and d not in HOLIDAYS


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def prev_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


@lru_cache(maxsize=8192)
def hours_for(d: date) -> Hours:
    base = epoch(d, time(0, 0))
    m = lambda h, mi: base + h * 3600 + mi * 60  # noqa: E731
    if d >= date(2026, 12, 7):
        return Hours(m(9, 15), m(15, 30), m(15, 40), m(15, 45), m(15, 30))
    if d >= date(2026, 8, 3):
        return Hours(m(9, 15), m(15, 15), m(15, 35), m(15, 40), m(15, 40))
    return Hours(m(9, 15), m(15, 30), m(15, 30), m(15, 30), m(15, 30))


def session_close(d: date, segment: str) -> int:
    h = hours_for(d)
    return h.fno_close if segment == "FNO" else h.cash_close


def in_session(ts: float, segment: str = "CASH") -> bool:
    d = ist_date(ts)
    if not is_trading_day(d):
        return False
    return hours_for(d).open <= ts < session_close(d, segment)


@lru_cache(maxsize=65536)
def _intraday_bounds(d: date, segment: str, minutes: int, idx: int) -> tuple[int, int, bool]:
    start = hours_for(d).open + idx * minutes * 60
    end = start + minutes * 60
    close = session_close(d, segment)
    return start, min(end, close), end > close


def bucket(ts: float, minutes: int, label: str, segment: str) -> tuple[int, int, bool]:
    """Start, end and 'short' flag of the candle that contains ts."""
    d = ist_date(ts)
    h = hours_for(d)
    if minutes:
        return _intraday_bounds(d, segment, minutes, int((ts - h.open) // (minutes * 60)))
    if label == "1D":
        # The official close comes out of the auction, so the day is final only after it.
        return h.open, max(h.auction_end, session_close(d, segment)), False
    monday = d - timedelta(days=d.weekday())
    first, last = monday, monday + timedelta(days=4)
    while not is_trading_day(first) and first < d:
        first += timedelta(days=1)
    while not is_trading_day(last) and last > d:
        last -= timedelta(days=1)
    last = max(last, d)
    return hours_for(first).open, max(hours_for(last).auction_end, session_close(last, segment)), False
