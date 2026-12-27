"""When Upstox refuses the live connection, the same instruments are read as quotes."""
import time

import pytest

from n50.broker import upstox as up
from n50.broker.base import BrokerError
from n50.broker.upstox import NIFTY_KEY, UpstoxFeed, read_quotes

BOOK = {"buy": [{"quantity": 0, "price": 0}, {"quantity": 5, "price": 99.9}], "sell": [{"quantity": 7, "price": 100.1}]}
DATA = {"NSE_INDEX:Nifty 50": {"instrument_token": NIFTY_KEY, "last_price": 25_263.65, "net_change": 63.65, "last_trade_time": "1798430400000", "volume": None, "depth": None},
        "NSE_EQ:TCS": {"instrument_token": "NSE_EQ|TCS", "last_price": 100.0, "net_change": -2.0, "last_trade_time": "1798430401500", "volume": 500, "average_price": 100.2, "oi": 0.0,
                       "total_buy_quantity": 900.0, "total_sell_quantity": 700.0, "depth": BOOK},
        "NSE_EQ:XYZ": {"instrument_token": "NSE_EQ|XYZ", "last_price": 5.0}, "NSE_EQ:NEW": {"instrument_token": "NSE_EQ|NEW", "last_price": 0}}


def test_quotes_become_the_same_ticks():
    a, b = read_quotes(DATA, {NIFTY_KEY: "NIFTY", "NSE_EQ|TCS": "TCS", "NSE_EQ|NEW": "NEW"}, 1798430402.0)
    assert (a.symbol, a.price, a.ts, a.volume_total, a.prev_close) == ("NIFTY", 25_263.65, 1798430400.0, None, 25_200.0)
    assert (b.symbol, b.ts, b.volume_total, b.bid, b.ask, b.vwap, b.buy_orders, b.sell_orders, b.prev_close, b.recv_ts) == ("TCS", 1798430401.5, 500, 99.9, 100.1, 100.2, 900, 700, 102.0, 1798430402.0)


class Answer:
    def __init__(self, code, body):
        self.status_code, self.body = code, body

    def json(self):
        return self.body


@pytest.mark.parametrize("public", [False, True])
def test_a_refused_live_feed_falls_back_to_quotes_and_is_tried_again(monkeypatch, public):
    asked, said, got = [], [], []
    monkeypatch.setattr("requests.get", lambda *a, **k: asked.append(1) or Answer(401, {"errors": [{"errorCode": "UDAPI100058", "message": "No segments"}]}))
    monkeypatch.setenv("GITHUB_ACTIONS", "true") if public else monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(UpstoxFeed, "EVERY", .2)
    monkeypatch.setattr(UpstoxFeed, "AGAIN", .5)

    class Source:
        def quotes(self, keys):
            assert keys[0] == NIFTY_KEY
            return DATA
    f = UpstoxFeed("tok", Source())
    f.start({NIFTY_KEY: "NIFTY"}, got.append, said.append)
    time.sleep(.3)
    f.add({"NSE_EQ|TCS": "OPT:NSE_EQ|TCS"})                                       # an option that a trade watches joins in
    time.sleep(1.2)
    f.stop()
    assert len(asked) >= 2 and {t.symbol for t in got} == {"NIFTY", "OPT:NSE_EQ|TCS"}
    assert said[0].startswith("quotes every") and ("UDAPI100058" in said[0] and "segments" not in said[0]) == public


def test_when_quotes_fail_too_it_says_so(monkeypatch):
    said = []
    monkeypatch.setattr("requests.get", lambda *a, **k: Answer(403, {}))

    class Source:
        def quotes(self, keys):
            raise BrokerError("Upstox refused the token")
    f = up.UpstoxFeed("tok", Source())
    f.start({NIFTY_KEY: "NIFTY"}, lambda t: None, said.append)
    time.sleep(.3)
    f.stop()
    assert said == ["refused: answer 403. Quotes: Upstox refused the token"]
