from datetime import date

import pytest

from n50.context.breadth import BreadthEngine
from n50.context.flow import Footprint
from n50.context.news import Event, NewsEngine
from n50.context.options import binomial, black_scholes, implied_vol, monte_carlo, parity_gap, pick_option, read_chain
from n50.market.clock import epoch
from n50.market.model import ClosedCandle, Side
from n50.market.universe import members
from n50.trade.pricing import ModelOptions
from datetime import time as T

M = members(date(2026, 12, 28))


def test_option_prices_match_the_reference_image_and_each_other():
    c, p = black_scholes(100, 100, 1, .05, .2), black_scholes(100, 100, 1, .05, .2, False)
    assert c.price == pytest.approx(10.4506, abs=1e-4) and p.price == pytest.approx(5.5735, abs=1e-4)
    assert binomial(100, 100, 1, .05, .2) == pytest.approx(c.price, abs=0.01)
    mc, se = monte_carlo(100, 100, 1, .05, .2)
    assert abs(mc - c.price) < 4 * se
    assert parity_gap(c.price, p.price, 100, 100, 1, .05) == pytest.approx(0, abs=1e-9)
    assert implied_vol(c.price, 100, 100, 1, .05) == pytest.approx(.2, abs=1e-6)


def test_greeks_match_small_price_changes():
    f = lambda s=100, v=.2, t=.1, r=.05: black_scholes(s, 102, t, r, v)  # noqa: E731
    g, e = f(), 1e-3
    assert g.delta == pytest.approx((f(100 + e).price - f(100 - e).price) / (2 * e), rel=1e-4)
    assert g.gamma == pytest.approx((f(100 + e).delta - f(100 - e).delta) / (2 * e), rel=1e-4)
    assert g.vega == pytest.approx((f(v=.2 + e).price - f(v=.2 - e).price) / (2 * e) / 100, rel=1e-3)
    assert g.theta == pytest.approx(-(f(t=.1 + 1e-5).price - f(t=.1 - 1e-5).price) / 2e-5 / 365, rel=1e-3)
    assert g.vanna == pytest.approx((f(v=.2 + e).delta - f(v=.2 - e).delta) / (2 * e), rel=1e-3)


def test_strike_picker_obeys_delta_and_money():
    now = epoch(date(2026, 12, 30), T(10))
    chain = ModelOptions().chain("NIFTY", 25010, now)
    c, _ = pick_option(chain, 25010, True, 18000, now)
    assert c.call and .40 <= c.delta <= .65 and c.ask * c.lot <= 18000
    c, _ = pick_option(chain, 25010, False, 18000, now)
    assert not c.call
    assert pick_option(chain, 25010, True, 2000, now)[0] is None
    v = read_chain(chain, 25010, now)
    assert v.call_wall > 25010 > v.put_wall and v.parity_flags == ()


def test_fifty_stocks_and_membership_dates():
    assert len(M) == 50 and sum(m.weight for m in M) == pytest.approx(100)
    old = {m.symbol for m in members(date(2026, 8, 3))}
    assert "WIPRO" in old and "BSE" not in old and "BSE" in {m.symbol for m in M}


def test_breadth_blocks_a_move_carried_by_few_stocks():
    b = BreadthEngine(M)
    for s in b.stocks.values():
        s.open, s.last = 100, 101
    assert b.allows(Side.LONG)[0] and not b.allows(Side.SHORT)[0]
    for s in list(b.stocks.values()):
        s.last = 99
    for k in ("HDFCBANK", "ICICIBANK", "RELIANCE"):
        b.stocks[k].last = 106
    assert not b.allows(Side.LONG)[0]


def test_footprint_and_trapped_buyers():
    f = Footprint(seconds=60)
    total, t0 = 0, 1_000_000_200
    for k in range(12):
        for j in range(10):
            total += 65
            f.update(t0 + 60 * k + j, 100, total, None, 99.5, 100)
    s = t0 + 720
    for j, (p, q) in enumerate([(100, 650), (109, 6500), (110, 13000), (102, 650)]):
        total += q
        f.update(s + j * 10, p, total, None, p - 1, p)
    c = ClosedCandle("NIFTY", "1m", s, s + 60, 101, 110, 100, 102)
    assert f.trapped(c, Side.LONG) is True and f.trapped(c, Side.SHORT) is False
    assert f.big_trades(1)[0]["qty"] == 13000
    assert Footprint().trapped(c, Side.LONG) is None


def test_news_links_fades_blocks_and_never_uses_the_future():
    n = NewsEngine(M, events=[Event(date(2026, 12, 28), "09:45", "10:45", "RBI policy")])
    now = epoch(date(2026, 12, 28), T(12))
    assert n.add("Infosys hit by fraud probe and penalty", "x", None, now).symbols == ("INFY",)
    assert n.add("Infosys hit by fraud probe, and penalty!", "y", None, now + 1) is None
    assert n.add("Some small company announces AGM", "x", None, now) is None
    assert n.check("INFY", Side.LONG, now - 60)[0] == 1.0
    assert n.check("INFY", Side.LONG, now + 60)[0] < 1.0 and n.check("INFY", Side.SHORT, now + 60)[0] == 1.0
    assert abs(n.mood("INFY", now + 86400)) < 0.01
    assert n.check("TCS", Side.LONG, epoch(date(2026, 12, 28), T(10)))[0] == 0.0


def test_news_feed_cannot_use_xml_tricks():
    bad = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><rss><item><title>&b;</title></item></rss>'
    with pytest.raises(Exception):
        NewsEngine(M).parse(bad, "x")


def test_a_broken_news_page_never_stops_the_trading():
    """29 December 2026, 9:19 AM: the exchange sent a page that was cut off, and the whole test stood still."""
    from types import SimpleNamespace

    from n50.app.feeds import Feeds

    f = Feeds.__new__(Feeds)
    f.e = SimpleNamespace(news=NewsEngine([]), status={"NSE announcements": "ok"})
    f._read("NSE announcements", b"<rss><channel><item><title>Reliance In")
    assert f.e.status["NSE announcements"] == "failing: ParseError"
    f._read("NSE announcements", b"<rss><channel><item><title>RBI keeps the repo rate</title></item></channel></rss>")
    assert len(f.e.news.items) == 1
