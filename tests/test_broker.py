import types
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from n50.broker.base import BrokerError, Fill, OutcomeUnknown
from n50.broker.groww import Groww
from n50.broker.live import LiveBroker
from n50.broker.ratelimit import RateLimiter, groww_limits
from n50.broker.upstox import parse
from n50.config import Gate
from n50.context.options import Contract
from n50.market.clock import IST
from n50.risk.gate import evaluate, issue


class Clock:
    t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_rate_limits_hold_in_every_window():
    k = Clock()
    r = RateLimiter((10, 1), (250, 60), now=k.now, sleep=k.sleep)
    at = []
    for _ in range(600):
        r.acquire()
        at.append(k.t)
    for n, w in ((10, 1), (250, 60)):
        assert all(at[i + n] - at[i] >= w for i in range(len(at) - n))


def test_exits_keep_a_reserved_share():
    k = Clock()
    r = RateLimiter((10, 1), reserve=.2, now=k.now, sleep=k.sleep)
    assert all(r.acquire(timeout=0) for _ in range(8)) and not r.acquire(timeout=0)
    assert r.acquire(urgent=True, timeout=0)


class GrowwAPITimeoutException(Exception):
    code = "504"


class GrowwAPIRateLimitException(Exception):
    code = "429"


class FakeSDK:
    def __init__(self):
        self.log, self.fail, self.status, self.held = [], {}, "EXECUTED", {}

    def get_all_instruments(self):
        exp = (date.today() + timedelta(days=5)).isoformat()
        return pd.DataFrame([
            dict(exchange="NSE", segment="CASH", trading_symbol="NIFTY", groww_symbol="NSE-NIFTY", series="", exchange_token="NIFTY", underlying_symbol="", instrument_type="IDX", expiry_date="", lot_size=1),
            dict(exchange="NSE", segment="FNO", trading_symbol="NIFTYX25000CE", groww_symbol="x", series="", exchange_token="1", underlying_symbol="NIFTY", instrument_type="CE", expiry_date=exp, lot_size=65)])

    def __getattr__(self, name):
        def f(timeout=None, **kw):
            self.log.append((name, kw))
            q = self.fail.get(name)
            if q:
                raise q.pop(0)
            return getattr(self, "_" + name)(**kw)
        return f

    def _place_order(self, **kw):
        return {"groww_order_id": "G1", "order_status": "NEW"}

    def _get_order_status_by_reference(self, **kw):
        return {"groww_order_id": "G1", "order_status": "OPEN"}

    def _get_order_detail(self, **kw):
        return {"order_status": self.status, "filled_quantity": 65 if self.status == "EXECUTED" else 0, "average_fill_price": 101.5}

    def _cancel_order(self, **kw):
        self.status = "CANCELLED"
        return {}

    def _create_smart_order(self, **kw):
        return {"smart_order_id": "S1"}

    def _get_quote(self, **kw):
        return {"last_price": 25000.5, "last_trade_time": 1766000000000, "volume": 10, "last_trade_quantity": 65, "bid_price": 25000, "offer_price": 25001, "open_interest": 5,
                "previous_open_interest": 4, "depth": {"buy": [], "sell": []}}

    def _get_option_chain(self, **kw):
        leg = {"trading_symbol": "NIFTYX25000CE", "ltp": 101, "open_interest": 9, "volume": 3, "greeks": {"delta": .5, "gamma": .001, "iv": 14.2}}
        return {"underlying_ltp": 25000, "strikes": {"25000": {"CE": leg}}}

    def _get_historical_candles(self, **kw):
        d = datetime.now(IST).replace(second=0, microsecond=0)
        rows = [[(d - timedelta(minutes=k)).strftime("%Y-%m-%dT%H:%M:%S"), 1, 2, .5, 1.5, 10, None] for k in (3, 2, 1, 0)]
        return {"candles": rows}


@pytest.fixture
def g():
    k = Clock()
    api = FakeSDK()
    lim = {n: RateLimiter(*r.limits, now=k.now, sleep=k.sleep) for n, r in groww_limits().items()}
    return Groww(api, lim, sleep=k.sleep)


C = Contract("NIFTYX25000CE", "NIFTY", 25000, True, 2_000_000_000, 65, 101, 100, 102, iv=.14)


def test_timeout_on_an_order_is_checked_not_repeated(g):
    g.api.fail["place_order"] = [GrowwAPITimeoutException()]
    f = g.buy(C, 65, 101.51, "n50-12345678-b")
    names = [n for n, _ in g.api.log]
    assert names.count("place_order") == 1 and "get_order_status_by_reference" in names
    assert f.qty == 65 and f.price == 101.5


def test_unfilled_buy_is_cancelled(g):
    g.api.status = "OPEN"
    assert g.buy(C, 65, 101.5, "n50-12345678-b").qty == 0
    assert "cancel_order" in [n for n, _ in g.api.log]


def test_reads_are_retried_and_prices_rounded_to_a_tick(g):
    g.api.fail["get_quote"] = [GrowwAPIRateLimitException(), GrowwAPITimeoutException()]
    assert g.quote("NIFTY").price == 25000.5
    g.buy(C, 65, 101.51, "n50-12345678-b")
    assert [k for n, k in g.api.log if n == "place_order"][0]["price"] == 101.55


def test_protection_is_a_stop_limit_with_room(g):
    g.protect(C, 65, 80, 150, "n50-12345678-p")
    k = g.api.log[-1][1]
    assert k["stop_loss"]["order_type"] == "SL" and float(k["stop_loss"]["price"]) < float(k["stop_loss"]["trigger_price"]) == 80
    assert k["transaction_type"] == "SELL" and k["net_position_quantity"] == 65 and k["product_type"] == "NRML"


def test_chain_and_expiry_mapping(g):
    e = g.expiries("NIFTY")
    c = g.option_chain("NIFTY", e[0])[0]
    assert c.lot == 65 and c.iv == pytest.approx(.142) and c.call and c.strike == 25000


def test_bad_reference_is_refused(g):
    with pytest.raises(BrokerError):
        g.buy(C, 65, 100, "no spaces allowed here!")


def permit():
    t = [dict(net=100.0, day=f"d{i}", paper_only=False) for i in range(60)]
    return issue(evaluate(t, 20000, Gate()), True)


class Orders:
    def __init__(self, fill=65, held=65, protect_error=None):
        self.fill, self.held, self.err, self.log = fill, held, protect_error, []

    def buy(self, c, q, p, ref):
        self.log.append(("buy", q))
        return Fill("1", self.fill, 101, "EXECUTED")

    def sell(self, c, q, p, ref):
        self.log.append(("sell", q))
        self.held -= q
        return Fill("2", q, 99, "EXECUTED")

    def protect(self, *a):
        self.log.append(("protect", a[1]))
        if self.err:
            raise self.err
        return "S"

    def cancel_protection(self, i):
        self.log.append(("cancel", i))

    def positions(self):
        return {C.symbol: self.held}


def pos():
    return types.SimpleNamespace(contract=C, qty=65, premium_in=101.0, entry_spot=25000.0, entry_ts=1_999_600_000, exit_reason=None, order={},
                                 idea=types.SimpleNamespace(stop=24970.0, target=25060.0))


def broker(o, yes=True, alerts=None):
    return LiveBroker(o, permit(), lambda p: yes, lambda c: (99, 100), (alerts if alerts is not None else []).append)


def test_real_orders_need_a_permit_and_your_approval():
    with pytest.raises(PermissionError):
        LiveBroker(Orders(), None, lambda p: True, lambda c: (1, 1))
    o = Orders()
    assert broker(o, yes=False).enter(pos()) is False and o.log == []


def test_part_fill_is_protected_at_its_real_size():
    o, p = Orders(fill=30), pos()
    assert broker(o).enter(p) and p.qty == 30 and ("protect", 30) in o.log


def test_refused_stop_means_sell_and_unclear_stop_means_alert():
    p, alerts = pos(), []
    broker(Orders(protect_error=BrokerError("x")), alerts=alerts).enter(p)
    assert p.exit_reason and alerts
    p, alerts = pos(), []
    broker(Orders(protect_error=OutcomeUnknown("x")), alerts=alerts).enter(p)
    assert p.exit_reason is None and "Check your Groww orders" in alerts[0]


def test_never_sells_more_than_is_held():
    o, p = Orders(held=0), pos()
    b = broker(o)
    b.enter(p)
    assert b.exit(p, "stop") is None and not [x for x in o.log if x[0] == "sell"]
    assert o.log[-1][0] == "cancel"


def test_upstox_message():
    m = {"NSE_FO|1": {"fullFeed": {"marketFF": {"ltpc": {"ltp": 25050.5, "ltt": "1766000000123", "ltq": "1300"}, "vtt": "900000", "oi": 5.0,
                                                 "marketLevel": {"bidAskQuote": [{"bidP": 25050, "askP": 25050.5, "bidQ": "65", "askQ": "65"}]}}}}, "other": {}}
    t, = parse(m, {"NSE_FO|1": "NIFTY-FUT"}, 0)
    assert (t.price, t.qty, t.volume_total, t.bid, t.ask, t.ts) == (25050.5, 1300, 900000, 25050, 25050.5, 1766000000.123)


def test_price_feed_uses_groww_message_format(g, monkeypatch):
    import growwapi
    from growwapi.groww.constants import FeedConstants as F
    from growwapi.groww.proto.proto_parser import parse_map
    from growwapi.groww.proto.stocks_socket_response_pb2 import StocksSocketResponseProtoDto as Msg

    m = Msg()
    m.stocksLiveIndices.value, m.stocksLiveIndices.tsInMillis = 25000.5, 1766000000123

    class Feed:
        def __init__(self, api):
            self.cb = None

        def subscribe_index_value(self, items, on_data_received):
            assert items == [{"exchange": "NSE", "segment": "CASH", "exchange_token": "NIFTY"}]
            self.cb = on_data_received

        def get_index_value(self):
            return {"NSE": {"CASH": {"NIFTY": parse_map[F.LIVE_INDEX](m.SerializeToString())}}}

        def consume(self):
            self.cb({})
            self.cb({})  # the same message twice counts once
            m.stocksLiveIndices.value = 0
            self.cb({})

    monkeypatch.setattr(growwapi, "GrowwFeed", Feed)
    got = []
    g.stream(["NIFTY"], got.append)
    import time
    time.sleep(.2)
    assert [(t.symbol, t.price, t.ts) for t in got] == [("NIFTY", 25000.5, 1766000000.123)]


def test_live_mode_end_to_end_with_a_pretend_broker(tmp_path):
    """Every unit bought is sold, protection is always placed, and the auction strategy stays on paper."""
    from n50.app.engine import Engine
    from n50.broker.sim import SimMarket
    from n50.config import Settings
    from n50.store import Journal
    from n50.trade.pricing import ModelOptions

    class Book:
        def __init__(self):
            self.held, self.log = {}, []

        def buy(self, c, q, p, ref):
            self.held[c.symbol] = self.held.get(c.symbol, 0) + q
            self.log.append("buy")
            return Fill("1", q, p, "EXECUTED")

        def sell(self, c, q, p, ref):
            assert q <= self.held[c.symbol]
            self.held[c.symbol] -= q
            self.log.append("sell")
            return Fill("2", q, p, "EXECUTED")

        def protect(self, *a):
            self.log.append("protect")
            return "S"

        def cancel_protection(self, i):
            self.log.append("cancel")

        def positions(self):
            return dict(self.held)

    book, now, opts = Book(), [0.0], ModelOptions()
    b = LiveBroker(book, permit(), lambda p: True, lambda c: opts.quote(c, e.desk.last[c.underlying], now[0]))
    sim = SimMarket(date(2026, 12, 28), seed=9, nifty_days=20, stock_days=2)
    e = Engine(Settings(), opts, Journal(tmp_path / "j.db"), day=date(2026, 12, 28), label="Live test", broker=b, clock=lambda: now[0])
    e.warm(sim.history())
    for n, batch in enumerate(sim.ticks(15)):
        now[0] = batch[0].ts
        for t in batch:
            e._tick(t)
        e._clock(now[0])
        if n >= 1559:
            break
    assert e.mode == "live" and len(e.desk.trades) >= 1 and not e.desk.open
    assert not any(book.held.values()) and book.log[:3] == ["buy", "protect", "cancel"]
    assert not any(t.paper_only for t in e.desk.trades)


def test_upstox_nearest_future():
    from n50.broker.upstox import near_future_key

    base = dict(segment="NSE_FO", instrument_type="FUT", underlying_symbol="NIFTY")
    rows = [dict(base, expiry=1000_000, instrument_key="old"), dict(base, expiry=3000_000, instrument_key="far"),
            dict(base, expiry=2000_000, instrument_key="near"), dict(base, expiry=2000_000, instrument_key="x", underlying_symbol="BANKNIFTY")]
    assert near_future_key(rows, "NIFTY", 1500) == "near"
