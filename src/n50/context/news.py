"""News can block a trade or make it smaller. It never opens one."""
from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree

from ..market.clock import IST
from ..market.model import Side
from ..market.universe import Member

FEEDS = {
    "NSE announcements": "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml",
    "NSE financial results": "https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml",
    "NSE board meetings": "https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml",
    "RBI press releases": "https://rbi.org.in/pressreleases_rss.xml",
}

# Small finance word list, used when FinBERT is not installed.
_POS = ("beats beat surge surges jumps rally rallies record upgrade upgraded wins win bags order orders profit rises "
        "growth approval approves strong higher dividend buyback bonus expands acquisition outperform").split()
_NEG = ("misses miss falls slump slumps plunge plunges crash downgrade downgraded loss losses fraud probe penalty fine "
        "resigns resignation default weak lower cuts ban raid lawsuit recall strike shutdown delay warns warning fire").split()
_BIG = ("repo rate", "monetary policy", "union budget", "war", "circuit", "gdp", "inflation", "cpi", "crude",
        "federal reserve", "tariff", "sebi", "resign", "fraud", "results", "default")


@dataclass(slots=True)
class Item:
    id: str
    title: str
    source: str
    published: float | None
    seen: float               # when this system first saw it; tests may use only this
    symbols: tuple[str, ...]  # "NIFTY" for market-wide items
    score: float              # -1 to 1
    weight: float             # importance, 0 to 1


@dataclass(frozen=True, slots=True)
class Event:
    day: date
    start: str   # HH:MM
    end: str
    name: str
    symbol: str = "NIFTY"


class LexiconScorer:
    name = "word list"

    def __call__(self, text: str) -> float:
        w = re.findall(r"[a-z]+", text.lower())
        p, n = sum(x in _POS for x in w), sum(x in _NEG for x in w)
        return (p - n) / (p + n + 1)


class FinbertScorer:
    """Runs on your machine. Install with: pip install "n50[finbert]"."""

    name = "FinBERT"

    def __init__(self) -> None:
        from transformers import pipeline

        self._p = pipeline("text-classification", model="ProsusAI/finbert", top_k=None)

    def __call__(self, text: str) -> float:
        s = {x["label"]: x["score"] for x in self._p(text[:400])[0]}
        return s.get("positive", 0) - s.get("negative", 0)


def make_scorer():
    try:
        return FinbertScorer()
    except Exception:  # not installed, or the model could not be downloaded
        return LexiconScorer()


def _aliases(m: Member) -> list[str]:
    n = re.sub(r"\b(ltd|limited|industries|company|corporation|products|services|laboratories)\b\.?", "", m.name, flags=re.I)
    return [a for a in {m.name.lower(), n.strip().lower()} if len(a) >= 3]


class NewsEngine:
    def __init__(self, members: list[Member], scorer=None, half_life: float = 3600.0, events: list[Event] = ()):
        self.scorer = scorer or LexiconScorer()
        self.half_life = half_life
        self.events = list(events)
        self.items: dict[str, Item] = {}
        self._match = [(m.symbol, re.compile(r"(?<![\w&])(" + "|".join(re.escape(a) for a in _aliases(m)) + r")(?![\w&])", re.I))
                       for m in members]
        self._tick = {m.symbol: re.compile(rf"(?<![\w&-]){re.escape(m.symbol)}(?![\w&-])") for m in members}

    def link(self, title: str) -> tuple[str, ...]:
        hit = [s for s, rx in self._match if rx.search(title) or self._tick[s].search(title)]
        if hit:
            return tuple(hit)
        return ("NIFTY",) if any(k in title.lower() for k in _BIG) else ()

    def add(self, title: str, source: str, published: float | None, seen: float) -> Item | None:
        title = re.sub(r"\s+", " ", title or "").strip()
        key = hashlib.sha1(re.sub(r"[^a-z0-9]+", "", title.lower()).encode()).hexdigest()[:16]
        if not title or key in self.items:
            return None
        syms = self.link(title)
        if not syms:
            return None
        big = 1.0 if any(k in title.lower() for k in _BIG) else 0.5
        it = Item(key, title, source, published, seen, syms, float(self.scorer(title)), big)
        self.items[key] = it
        if len(self.items) > 3000:
            for k in list(self.items)[:1000]:
                del self.items[k]
        return it

    def parse(self, xml: bytes, source: str, seen: float | None = None) -> list[Item]:
        seen = seen or time.time()
        out = []
        for n in ElementTree.fromstring(xml).iter("item"):
            t, desc = n.findtext("title") or "", n.findtext("description") or ""
            pub = None
            raw = (n.findtext("pubDate") or "").strip()
            try:
                pub = parsedate_to_datetime(raw).timestamp()
            except Exception:
                try:
                    pub = datetime.strptime(raw, "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST).timestamp()
                except ValueError:
                    pass
            it = self.add(f"{t}: {desc}"[:300] if desc else t, source, pub, seen)
            if it:
                out.append(it)
        return out

    def mood(self, symbol: str, now: float) -> float:
        """Weighted, fading score from -1 to 1."""
        num = den = 0.0
        for it in self.items.values():
            if it.seen > now or symbol not in it.symbols:
                continue
            w = it.weight * 0.5 ** ((now - it.seen) / self.half_life)
            num += w * it.score
            den += w
        return num / (den + 0.5)

    def check(self, symbol: str, side: Side, now: float) -> tuple[float, str]:
        """Size multiplier (0 blocks the trade) and the reason."""
        t = datetime.fromtimestamp(now, IST)
        for e in self.events:
            if e.day == t.date() and e.symbol in (symbol, "NIFTY") and e.start <= t.strftime("%H:%M") < e.end:
                return 0.0, f"no new trades around {e.name}"
        m = self.mood(symbol, now) * side
        if m <= -0.35:
            return 0.0, f"news is against this trade ({m:+.2f})"
        if m <= -0.15:
            return 0.5, f"news leans against this trade ({m:+.2f})"
        return 1.0, "no news against it"
