"""Why does Upstox refuse the live feed? Prints status and error codes only, never the token or the address it gives."""
import base64
import json
import os
import ssl
import time

import requests

T = os.environ["UPSTOX_ACCESS_TOKEN"]
print("length", len(T), "| spaces or line breaks at the ends:", T != T.strip(), "| parts:", T.count(".") + 1, "| starts like a token:", T.startswith("eyJ"), "| quotes or name inside:", any(c in T for c in "\"'= "))
try:
    p = T.split(".")[1]
    c = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    print("made", time.strftime("%Y-%m-%d %H:%M", time.gmtime(c["iat"])), "UTC | valid until", time.strftime("%Y-%m-%d", time.gmtime(c["exp"])), "| extended", c.get("isExtended"), "| plus", c.get("isPlusPlan"))
except Exception as x:
    print("cannot be read as a token:", type(x).__name__)


def ask(path, token=T, **params):
    r = requests.get("https://api.upstox.com" + path, params=params or None, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=15)
    try:
        j = r.json()
        said = j.get("status"), [(e.get("errorCode"), e.get("message")) for e in j.get("errors") or []]
    except ValueError:
        j, said = {}, f"not JSON, {len(r.text)} characters, server {r.headers.get('server')}, title {r.text[r.text.find('<title>') + 7:][:60]!r}"
    print(f"{path:<52} {r.status_code} {said}")
    return r.status_code, j


ask("/v3/historical-candle/intraday/NSE_INDEX%7CNifty%2050/minutes/1")
ask("/v3/historical-candle/intraday/NSE_INDEX%7CNifty%2050/minutes/1", "wrong")
ask("/v2/option/chain", instrument_key="NSE_INDEX|Nifty 50", expiry_date="2026-12-29")
ask("/v2/option/chain", "wrong", instrument_key="NSE_INDEX|Nifty 50", expiry_date="2026-12-29")
ask("/v3/market-quote/ltp", instrument_key="NSE_INDEX|Nifty 50")
ask("/v2/feed/market-data-feed/authorize")
for n in range(3):
    s, j = ask("/v3/feed/market-data-feed/authorize")
    if s == 200:
        from websockets.sync.client import connect
        d = j["data"]
        try:
            with connect(d.get("authorized_redirect_uri") or d.get("authorizedRedirectUri"), ssl=ssl.create_default_context()) as ws:
                ws.send(json.dumps({"guid": "x", "method": "sub", "data": {"mode": "full", "instrumentKeys": ["NSE_INDEX|Nifty 50"]}}).encode())
                print("live feed: connected, first message of", len(ws.recv(timeout=15)), "bytes")
            break
        except Exception as x:
            print("live feed:", type(x).__name__, getattr(getattr(x, "response", None), "status_code", ""), str(x)[:80] if "code=" not in str(x) else "")
    time.sleep(5)
