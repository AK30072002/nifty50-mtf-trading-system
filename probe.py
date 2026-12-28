import json, time, urllib.request, gzip
from urllib.parse import quote
def get(u):
    r = urllib.request.Request(u, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; paper-trading notes)"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.read()
k = quote("NSE_INDEX|Nifty 50", safe="")
for u in (f"https://api.upstox.com/v3/historical-candle/{k}/minutes/1/2026-12-24/2026-12-23", f"https://api.upstox.com/v3/historical-candle/intraday/{k}/minutes/1",
          "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz", "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml", "https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml",
          "https://rbi.org.in/pressreleases_rss.xml", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "https://www.livemint.com/rss/markets", "https://www.moneycontrol.com/rss/marketreports.xml",
          "https://www.thehindubusinessline.com/markets/feeder/default.rss", "https://www.business-standard.com/rss/markets-106.rss", "https://www.investing.com/rss/news_25.rss"):
    try:
        b = get(u); b = gzip.decompress(b)[:300] if u.endswith("gz") else b
        import re
        print("OK", u, len(b), b[:260] if b[:1] in b"{[" else (len(re.findall(rb"<item", b)), re.findall(rb"<pubDate>(.*?)</pubDate>", b)[:2], [x[:90] for x in re.findall(rb"<title>(.*?)</title>", b, re.S)[2:5]]))
    except Exception as x: print("NO", u, x)
