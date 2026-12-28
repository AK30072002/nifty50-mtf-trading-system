"""Headlines from public news feeds and the planned events of the week. They are only written down beside the test, which does not use any news."""
from __future__ import annotations

import html
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree

from n50.context.news import _aliases

from .names import NIFTY, STOCKS

FEEDS = {
    "Economic Times": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "Mint": "https://www.livemint.com/rss/markets", "BusinessLine": "https://www.thehindubusinessline.com/markets/feeder/default.rss",
    "Business Standard": "https://www.business-standard.com/rss/markets-106.rss", "Investing.com commodities": "https://www.investing.com/rss/news_11.rss", "Investing.com economy": "https://www.investing.com/rss/news_95.rss",
    "investingLive": "https://investinglive.com/feed/news/", "US central bank": "https://www.federalreserve.gov/feeds/press_all.xml",
}
CALENDAR = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
BIG = r"\bfed\b|federal reserve|powell|fomc|rate (?:cut|hike|decision)|interest rate|inflation|\bcpi\b|\bpce\b|payrolls?|jobs report|tariffs?|\bwar\b|strike[sd]?\b|missile|attack|ceasefire|sanctions|shutdown|iran|russia|china"
ABOUT = r"nifty|sensex|d.street|dalal|indian (?:stock|share|equit|market)|\brbi\b|repo rate|\bfii|\bfpi|\bdii|rupee|\bsebi\b|\bgst\b|union budget|crude|\boil\b|" + BIG
ADVICE = r"stocks? to (?:watch|buy)|top picks|recommend|target price|should you|how to|\bipo\b|gmp|buzzing"          # says nothing about where the index goes
NAMES = {m.symbol: re.compile(r"(?<![\w&])(?:" + "|".join(re.escape(x) for x in _aliases(m)) + r")(?![\w&])", re.I) for m in STOCKS.values()}
# Rough: which way a headline should push this market. The notes check whether price followed.
UP = r"surge|soar|jump|rall(?:y|ies)|gain|climb|record high|rebound|inflow|approv|adopt|buys|rate cut|dovish|rise"
DOWN = r"slump|plunge|crash|tumble|slide|slip|fall|drop|sell.?off|outflow|hack|exploit|ban\b|lawsuit|liquidat|rate hike|hawkish|firm dollar|strong(?:er)? dollar|weigh|low\b"
AFRAID = r"\bwar\b|missile|attack|strike[sd]?\b|sanctions|invasion|escalat|tension"
CALM = r"ceasefire|peace|truce|direct talks|deal reached|reduces? .*tension"


def _get(url: str) -> bytes:
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; paper-trading notes)"})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.read()


def _when(raw: str) -> float | None:
    raw = raw.strip()
    try:
        d = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(raw)
        except ValueError:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def tone(title: str, market: str) -> int:
    t = title.lower()
    if re.search(CALM, t):
        return 1
    if re.search(AFRAID, t):
        return -1
    x = bool(re.search(UP, t)) - bool(re.search(DOWN, t))
    return -x if market == NIFTY and re.search(r"\boil\b|crude", t) and not re.search(r"nifty|sensex", t) else x      # India buys its oil, so dearer oil is bad


def about(title: str) -> list[str]:
    if re.search(ADVICE, title.lower()):
        return []
    return ([NIFTY] if re.search(ABOUT, title.lower()) else []) + [k for k, rx in NAMES.items() if rx.search(title)]


def parse(xml: bytes, source: str) -> list[dict]:
    out = []
    for n in ElementTree.fromstring(xml).iter("item"):
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", n.findtext("title") or ""))).strip()
        title = re.sub(r"\s+", " ", re.sub(r"[<>`|\[\]]", "", title)).strip()
        ts, link = _when(n.findtext("pubDate") or ""), (n.findtext("link") or "").strip().split("?")[0]
        on = about(title)
        if title and ts and on:
            out.append(dict(ts=ts, source=source, title=title[:140], link=link if re.fullmatch(r"https://[\w./%~+-]+", link) else "", markets=on, planned=False, tone={k: tone(title, k) for k in on}))
    return out


def events(raw: bytes) -> list[dict]:
    """The week's planned numbers of India and the United States."""
    out = []
    for x in json.loads(raw):
        if x.get("country") in ("INR", "USD") and x.get("impact") in ("High", "Medium"):
            ts = datetime.fromisoformat(x["date"]).timestamp()
            say = ", ".join(f"{k} {x[k]}" for k in ("forecast", "previous") if x.get(k))
            out.append(dict(ts=ts, source="Calendar", title=f"{'India' if x['country'] == 'INR' else 'US'} {x['title']}" + (f" ({say})" if say else ""), link="", markets=[NIFTY], planned=True, big=x["impact"] == "High", tone={}))
    return out


def add(a: dict, now: float | None = None, get=_get) -> list[str]:
    now, wrong = now or time.time(), []
    old = {(x["source"], x["title"]) for x in a["news"]}
    for name, url in FEEDS.items():
        try:
            new = [x for x in parse(get(url), name) if (x["source"], x["title"]) not in old and x["ts"] >= a["began"] - 86400 and x["ts"] <= now + 600]
            for x in new:
                x["seen"] = now
            a["news"] += new
        except Exception as x:  # noqa: BLE001 a news page that does not answer must not stop the notes
            wrong.append(f"{name}: {type(x).__name__}")
    try:
        got = {(x["ts"], x["title"].split(" (")[0]): x for x in a["calendar"]}
        a["calendar"] = sorted((got | {(x["ts"], x["title"].split(" (")[0]): x for x in events(get(CALENDAR))}).values(), key=lambda x: x["ts"])
    except Exception as x:  # noqa: BLE001
        wrong.append(f"calendar: {type(x).__name__}")
    a["news"].sort(key=lambda x: x["ts"])
    return wrong


def everything(a: dict) -> list[dict]:
    """Planned events first: if both are near, they are named."""
    return [*a["calendar"], *a["news"]]


def reaction(x: dict, ch, now: float) -> tuple[float, float] | None:
    """The move in the hour after it, as a share and in units of the usual hour."""
    t = x["ts"]
    a, u = ch.ago(t, 0), ch.usual(t, 60)
    if now < t + 3600 or a is None or not u or t < ch.t[0]:
        return None
    b = ch.ago(t + 3600, 0)
    if ch.end(t + 3600) - ch.end(t) < 45:                          # the market was closed
        return None
    return b / a - 1, (b / a - 1) / u
