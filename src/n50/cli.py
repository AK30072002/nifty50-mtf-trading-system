"""Command line: n50 demo | check | backfill | backtest | paper | replay | report | live"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
import webbrowser
from datetime import date

from .config import Settings, load_env, load_settings
from .market.clock import is_trading_day, ist_date, next_trading_day, to_ist


def _serve(engine, port: int, open_page: bool) -> None:
    import uvicorn

    from .app.server import make_app

    url = f"http://127.0.0.1:{port}"
    print(f"Dashboard: {url}   (press Ctrl+C to stop)")
    if open_page:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    uvicorn.run(make_app(engine, port), host="127.0.0.1", port=port, log_level="warning")


def demo(cfg: Settings, a) -> None:
    from .app.engine import Engine
    from .broker.sim import SimMarket
    from .store import Journal
    from .trade.pricing import ModelOptions, nearest

    d = max(date.today(), date(2026, 12, 28))
    d = d if is_trading_day(d) else next_trading_day(d)
    sim = SimMarket(d, seed=a.seed)
    print("Making up 90 days of prices. This takes about half a minute...")
    now = [0.0]
    e = Engine(cfg, ModelOptions(cfg.model_iv), Journal(":memory:"), day=d, label="Demo: made-up prices", flow_quality="made-up trades",
               clock=lambda: now[0])
    e.warm(sim.history())
    e.status["prices"] = f"made up, {a.speed:g} times real speed"
    stop = threading.Event()

    def feed() -> None:
        for batch in sim.ticks():
            if stop.is_set():
                return
            while e._q.qsize() > 3000:  # keep made-up time from running ahead of the engine
                time.sleep(0.01)
            t = batch[0].ts
            e.tell(lambda t=t: now.__setitem__(0, t))
            for x in batch:
                e.post(x)
            if t % 60 == 0 and "NIFTY" in sim.level:
                spot = sim.level["NIFTY"]
                e.tell(lambda t=t, s=spot: e.set_chain(nearest(e.options.chain("NIFTY", s, t)), s, t))
            if t % 300 == 0:
                for m in sim.members:
                    oi = 1e6 * (1 + sim.rng.gauss(0, 0.01))
                    e.tell(lambda s=m.symbol, o=oi: e.set_oi(s, o, 1e6))
            time.sleep(5 / a.speed)

    now[0] = next(iter(e.runners.values())).pipe.last_ts
    e.start()
    threading.Thread(target=feed, daemon=True).start()
    try:
        _serve(e, a.port or cfg.port, not a.no_browser)
    finally:
        stop.set()
        e.stop()


def _groww():
    from .broker.groww import Groww

    g = Groww()
    g.login()
    return g


def _source(cfg: Settings) -> str:
    if cfg.source not in ("auto", "upstox", "groww"):
        raise ValueError(f'source must be "upstox", "groww" or "auto", not {cfg.source!r}')
    if cfg.source == "auto":
        if os.environ.get("UPSTOX_ACCESS_TOKEN"):
            return "upstox"
        if os.environ.get("GROWW_TOTP_TOKEN") or os.environ.get("GROWW_API_KEY"):
            return "groww"
        raise ValueError("no live data source is set up yet. Copy .env.example to .env and put your free Upstox Analytics Token after "
                         "UPSTOX_ACCESS_TOKEN= (steps are in README.md)")
    return cfg.source


def _check_upstox(cfg: Settings) -> None:
    """Tests every part of Upstox that paper trading needs, then listens to the live feed for 15 seconds."""
    from .app.feeds import UpstoxOptions
    from .broker.upstox import NIFTY_KEY, Upstox, UpstoxFeed
    from .market.clock import in_session

    u = Upstox(cache=cfg.data_dir)
    names = _symbols("all")
    missing = []
    for s in names:
        try:
            u.key(s)
        except Exception:
            missing.append(s)
    print(f"Instrument list: {len(u.rows):,} rows" + (f", MISSING {', '.join(missing)}" if missing else ", all 50 stocks found"))
    c = u.candles("NIFTY", 1, time.time() - 5 * 86400, time.time())
    print(f"History: {len(c)} one-minute NIFTY candles in the last 5 days" + (f", last close {c[-1].close:,.2f}" if c else ""))
    ex = UpstoxOptions(u, None).expiries("NIFTY", time.time())
    chain = [c for e in ex for c in u.option_chain("NIFTY", e)]
    print(f"Option chain for {' and '.join(map(str, ex))}: {len(chain)} contracts, lot {chain[0].lot if chain else 'unknown'}, {sum(bool(k.bid and k.ask) for k in chain)} with live bid and ask")
    got: dict[str, int] = {}
    full = [0]
    said: list[str] = []

    def tick(t) -> None:
        got[t.symbol] = got.get(t.symbol, 0) + 1
        full[0] += bool(t.volume_total and t.bid and t.ask and t.buy_orders)

    f = UpstoxFeed(source=u)
    f.start({NIFTY_KEY: "NIFTY", u.future_key("NIFTY"): "NIFTY-FUT"} | {u.key(s): s for s in names if s != "NIFTY" and s not in missing}, tick, said.append)
    print("Listening to the live feed for 15 seconds...")
    time.sleep(15)
    f.stop()
    print(f"Live feed: {said[-1] if said else 'no answer'}. {sum(got.values())} updates from {len(got)} of 52 instruments, {full[0]} with volume and order book")
    if not in_session(time.time()):
        print("The market is closed now, so one update for each instrument is all you should expect.")
    if len(got) <= 45:
        raise ValueError("prices do not arrive, so paper trading cannot start")
    print("Everything needed for `n50 paper` works." if said[-1] == "connected" else "Paper trading works on quotes. For the live feed, activate a trading segment in the Upstox app.")


def check(cfg: Settings, a) -> None:
    """Signs in and reads a few prices. Sends no orders."""
    if _source(cfg) == "upstox":
        return _check_upstox(cfg)
    g = _groww()
    print("Signed in to Groww.")
    q = g.quote("NIFTY")
    print(f"NIFTY {q.price:,.2f}")
    f = g.near_future("NIFTY", date.today())
    print(f"Near future {f['trading_symbol']}, lot {int(f['lot_size'])}")
    ex = g.expiries("NIFTY")
    print("Next expiries:", ", ".join(map(str, ex[:3])))
    chain = g.option_chain("NIFTY", ex[0])
    print(f"Option chain: {len(chain)} contracts, lot {chain[0].lot if chain else 'unknown'}")
    if chain and chain[0].lot != 65:
        print("Note: the lot size has changed from 65. The system uses Groww's number.")
    c = g.candles("NIFTY", 1, time.time() - 5 * 86400, time.time())
    print(f"History: {len(c)} one-minute candles in the last 5 days")
    print("Upstox:", "token found" if os.environ.get("UPSTOX_ACCESS_TOKEN") else "not set up. Add UPSTOX_ACCESS_TOKEN to see real order volume in the 50 stocks")


def _symbols(which: str) -> list[str]:
    from .market.universe import members

    names = [m.symbol for m in members(date.today())]
    return ["NIFTY"] + names if which == "all" else ["NIFTY"] if which == "index" else which.split(",")


def do_backfill(cfg: Settings, a) -> None:
    from .app.feeds import backfill
    from .store import CandleStore

    got = backfill(_groww(), CandleStore(cfg.data_dir), _symbols(a.symbols), a.days)
    print(f"Saved {sum(map(len, got.values())):,} one-minute candles for {len(got)} symbols in {cfg.data_dir / 'candles'}")


def _long_backtest(cfg: Settings, a) -> None:
    """Many years of minute files, in blocks scaled to today's index level."""
    from glob import glob

    from .research.backtest import Result, run
    from .research.history import VixOptions, blocks, read_minutes
    from .research.study import by_strategy, summarise

    if a.futures:
        return _day_trend_backtest(cfg, a)
    files = sorted(glob(a.minutes, recursive=True))
    print(f"Reading {len(files)} files...")
    candles = read_minutes(files, a.symbol, a.label)
    if not candles:
        sys.exit("No usable minutes in those files.")
    options = VixOptions(read_minutes(sorted(glob(a.vix, recursive=True)), "VIX", a.label)) if a.vix else None
    trades = []
    for cut, part in blocks(candles):
        trades += [t for t in run(part, cfg, options, symbol=a.symbol).trades if t.entry_ts >= cut]
        print(f"  tested up to {ist_date(part[-1].start)}: {len(trades)} trades", end="\r")
    if not trades:
        sys.exit("\nNo trades. The test needs more than 120 trading days, because the first 120 only warm the signals up.")
    print(f"\n\n{a.symbol}, {trades[0].day} to {trades[-1].day}, scaled to today's index level")
    print(f"Option prices come from a model{' that follows India VIX' if options else ''}. The 50-stock, news and order-flow filters are not applied.\n")
    groups = by_strategy(Result(trades, [], {}, 0, cfg.risk.capital))
    groups += [summarise(y, [t for t in trades if t.day[:4] == y]) for y in sorted({t.day[:4] for t in trades})]
    for s in groups:
        print(f"{s.name:<18}{s.trades:>6} trades  won {s.win_rate:>4.0%}  ₹{s.net:>7,.0f} a trade ({s.net_lo:,.0f} to {s.net_hi:,.0f})  {s.verdict}")


def _day_trend_backtest(cfg: Settings, a) -> None:
    """The day-trend setup with its volatility forecast and choice of contract, on old minutes of NIFTY, its future and India VIX."""
    from glob import glob

    from .research.daytrend import run
    from .research.history import read_minutes
    from .research.study import summarise
    from .risk.probability import chance_real

    if not a.vix:
        sys.exit("This test needs --vix as well, because option prices follow it.")
    nifty, future, vix = (read_minutes(sorted(glob(p, recursive=True)), s, a.label) for p, s in ((a.minutes, "NIFTY"), (a.futures, "FUT"), (a.vix, "VIX")))
    trades = run(nifty, future, vix, cfg)
    if not trades:
        sys.exit("No trades.")
    print(f"\nday_trend, {trades[0].day} to {trades[-1].day}, scaled to today's index level. Option prices come from a model that follows India VIX.\n")
    for name, part in [("all", trades)] + [(y, [t for t in trades if t.day[:4] == y]) for y in sorted({t.day[:4] for t in trades})]:
        s = summarise(name, part)
        print(f"{s.name:<6}{s.trades:>6} trades  won {s.win_rate:>4.0%}  ₹{s.net:>7,.0f} a trade ({s.net_lo:,.0f} to {s.net_hi:,.0f})")
    print(f"\nChance this is not luck, allowing for 50 ideas tried: {chance_real([t.net for t in trades], 50) or 0:.0%}")


def do_backtest(cfg: Settings, a) -> None:
    from .research.backtest import run
    from .research.study import by_strategy, coin_flip, tradeoff, walk_forward
    from .store import CandleStore

    if a.minutes:
        return _long_backtest(cfg, a)
    candles = CandleStore.from_csv(a.csv, a.symbol) if a.csv else CandleStore(cfg.data_dir).load(a.symbol)
    if not candles:
        sys.exit("No history found. Run `n50 backfill` first, or pass --csv with your own file.")
    res = run(candles, cfg, symbol=a.symbol)
    print(f"\n{a.symbol}: {res.days} trading days, {ist_date(candles[0].start)} to {ist_date(candles[-1].start)}")
    print("Option prices come from a model, not from recorded quotes. The 50-stock, news and order-flow filters are not applied.\n")
    print(f"{'strategy':<18}{'trades':>7}{'win rate':>22}{'net per trade':>26}{'result in R':>12}  verdict")
    for s in by_strategy(res):
        print(f"{s.name:<18}{s.trades:>7}{f'{s.win_rate:.0%} ({s.win_lo:.0%} to {s.win_hi:.0%})':>22}"
              f"{f'₹{s.net:,.0f} ({s.net_lo:,.0f} to {s.net_hi:,.0f})':>26}{s.r:>12.2f}  {s.verdict}")
    print("\nWhat a higher win rate costs (same entries and stops, different targets):")
    print(f"{'target':>8}{'win rate':>10}{'needed to break even':>23}{'result after costs':>20}")
    for r in tradeoff(candles, res.ideas):
        print(f"{r.target_r:>7}R{r.win_rate:>10.0%}{r.break_even:>23.0%}{r.net_r:>19.2f}R")
    two = lambda ideas: next(iter(tradeoff(candles, ideas, targets=(cfg.min_ratio,))), None)  # noqa: E731
    real = two(res.ideas)
    luck = [x for x in (two(coin_flip(candles, res.ideas, k)) for k in range(5)) if x]
    if real and luck:
        print(f"\nSame moments, random direction: {sum(x.net_r for x in luck) / len(luck):.2f}R after costs, against {real.net_r:.2f}R for the signals.")
        print("The signals have to beat the random number clearly, or they add nothing.")
    if a.walk:
        print("\nWalk-forward (settings chosen on earlier data, scored on later data):")
        parts = walk_forward(candles, cfg, lambda c, k: run(c, k, symbol=a.symbol))
        for w in parts:
            s = w["summary"]
            print(f"  from {ist_date(w['start'])}: min ratio {w['min_ratio']}, {s.trades} trades, {s.win_rate:.0%} won, ₹{s.net:,.0f} per trade")
        if not parts:
            print("  needs at least 160 trading days of history")


def _run(cfg: Settings, a, broker_factory=None, keep=None) -> None:
    from .app.engine import Engine
    from .app.feeds import GrowwOptions, LiveFeeds, UpstoxFeeds, UpstoxOptions, backfill
    from .broker.upstox import Upstox, UpstoxFeed
    from .context.news import Event, NewsEngine, make_scorer
    from .market.universe import members
    from .store import CandleStore, Journal, TickRecorder

    free = broker_factory is None and _source(cfg) == "upstox"   # real orders always go through Groww
    g = Upstox(cache=cfg.data_dir) if free else _groww()
    feed = UpstoxFeed(source=g) if free else None
    today = ist_date(time.time())
    events = [Event(**e) for e in cfg.events]
    journal = Journal(cfg.data_dir / "journal.db")
    options = UpstoxOptions(g, feed) if free else GrowwOptions(g)
    label = "Live: real money" if broker_factory else "Paper: real prices, no real orders"
    mem = members(today)
    e = Engine(cfg, options, journal, day=today, label=label, news=NewsEngine(mem, make_scorer(), events=events),
               flow_quality="broker ticks" if free else "estimate", memory=cfg.data_dir)
    if broker_factory:
        e.mode = "live"
        e.desk.broker = broker_factory(g, e, options)
        for t in journal.trades("paper"):
            e.record.add(t.strategy, t.win, t.net)
        e.desk.record = e.record
        cfg.risk.max_open = 1
    store = CandleStore(cfg.data_dir)
    hist = backfill(g, store, ["NIFTY"], 150)
    hist |= backfill(g, store, [m.symbol for m in mem], 45)
    e.warm(hist)
    e.restore(time.time())
    e.start()
    rec = TickRecorder(cfg.data_dir)
    feeds = UpstoxFeeds(g, e, feed, options, recorder=rec) if free else LiveFeeds(g, e, recorder=rec)
    feeds.start()
    try:
        keep(e) if keep else _serve(e, a.port or cfg.port, not a.no_browser)
    finally:
        feeds.stop()
        e.stop()


def replay(cfg: Settings, a) -> None:
    """Runs a recorded day again, price by price, as fast as the computer allows."""
    from .app.engine import Engine
    from .research.study import summarise
    from .store import CandleStore, Journal, TickRecorder
    from .trade.pricing import ModelOptions

    path = cfg.data_dir / "ticks" / f"{a.day}.jsonl.gz"
    if not path.exists():
        sys.exit(f"No recording for {a.day}. Recordings are made while `n50 paper` runs.")
    now = [0.0]
    d = date.fromisoformat(a.day)
    e = Engine(cfg, ModelOptions(cfg.model_iv), Journal(":memory:"), day=d, label=f"Replay of {a.day}", clock=lambda: now[0])
    start = to_ist(0).replace(year=d.year, month=d.month, day=d.day, hour=0, minute=0).timestamp()
    store = CandleStore(cfg.data_dir)
    e.warm({s: [c for c in store.load(s, start - 150 * 86400) if c.end <= start] for s in e.runners})
    n = 0
    for t in TickRecorder.read(path):
        n += 1
        now[0] = max(now[0], t.recv_ts or t.ts)
        e._tick(t)
        if now[0] - e._t_clock >= 1:
            e._t_clock = now[0]
            e._clock(now[0])
    e.desk.close_all(dict(e.desk.last), now[0], "end of recording")
    print(f"{n:,} price updates replayed. Option prices come from a model.")
    for t in e.desk.trades:
        print(f"  {to_ist(t.entry_ts):%H:%M:%S} {t.contract}, {t.strategy}: {t.reason}, ₹{t.net:,.0f}")
    s = summarise("replay", e.desk.trades)
    print(f"{s.trades} trades, ₹{s.net * s.trades:,.0f} after charges")


def paper(cfg: Settings, a) -> None:
    _run(cfg, a)


def do_week(cfg: Settings, a) -> None:
    from .week import week

    week(cfg, a, _run)


def _paper_checks(cfg: Settings):
    from .risk.gate import evaluate
    from .store import Journal

    t = Journal(cfg.data_dir / "journal.db").trades("paper")
    return evaluate([dict(net=x.net, day=x.day, paper_only=x.paper_only) for x in t], cfg.risk.capital, cfg.gate, len(cfg.strategies)), t


def report(cfg: Settings, a) -> None:
    from .research.study import summarise

    checks, trades = _paper_checks(cfg)
    if trades:
        s = summarise("paper", trades)
        print(f"{s.trades} paper trades, {s.win_rate:.0%} won ({s.win_lo:.0%} to {s.win_hi:.0%}), ₹{s.net:,.0f} per trade after costs")
    print("\nTo unlock live orders:")
    for c in checks:
        print(f"  [{'x' if c.passed else ' '}] {c.name}: {c.have} (needs {c.need})")


def live(cfg: Settings, a) -> None:
    from .broker.live import LiveBroker
    from .risk.gate import issue

    checks, _ = _paper_checks(cfg)
    try:
        permit = issue(checks, cfg.mode == "live" and os.environ.get("LIVE_ORDERS_ENABLED", "").lower() == "true")
    except PermissionError as e:
        report(cfg, a)
        sys.exit(f"\n{e}")
    if input("This will place real orders with real money. Type REAL MONEY to go on: ").strip() != "REAL MONEY":
        sys.exit("Stopped.")

    def make(g, engine, options):
        def alert(msg: str) -> None:
            logging.getLogger("n50.live").error(msg)
            engine._event("alert", {"why": msg})
        return LiveBroker(g, permit, engine.approve, lambda c: options.quote(c, engine.desk.last.get(c.underlying, c.strike), time.time()), alert)

    _run(cfg, a, make)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="n50", description="NIFTY 50 multi-timeframe signals, paper trading and research")
    p.add_argument("--config", default=None, help="settings file (default: config/settings.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, text in (("demo", demo, "run on made-up prices; needs no account"), ("check", check, "test the live data connection"),
                           ("paper", paper, "real prices, paper money"), ("live", live, "real orders; locked until paper results pass"),
                           ("report", report, "paper results and what is still needed for live")):
        s = sub.add_parser(name, help=text)
        s.set_defaults(fn=fn)
        s.add_argument("--port", type=int, default=None)
        s.add_argument("--no-browser", action="store_true")
        if name == "demo":
            s.add_argument("--speed", type=float, default=60, help="how many times faster than real time")
            s.add_argument("--seed", type=int, default=5)
    s = sub.add_parser("week", help="paper trading without a screen for some days; the state travels through the branch `results`")
    s.set_defaults(fn=do_week)
    s.add_argument("--test", required=True, help="name of the test; the same name carries on")
    s.add_argument("--first", required=True, help="first day, such as 2026-12-28")
    s.add_argument("--last", required=True, help="last day")
    s.add_argument("--rehearse", type=float, default=0, help="only run for this many seconds, on any day, and keep nothing")
    s = sub.add_parser("replay", help="run a recorded day again")
    s.set_defaults(fn=replay)
    s.add_argument("day", help="date, such as 2027-01-04")
    s = sub.add_parser("backfill", help="download 1-minute history from Groww")
    s.set_defaults(fn=do_backfill)
    s.add_argument("--symbols", default="index", help="index, all, or names separated by commas")
    s.add_argument("--days", type=int, default=730)
    s = sub.add_parser("backtest", help="test the strategies on history")
    s.set_defaults(fn=do_backtest)
    s.add_argument("--symbol", default="NIFTY")
    s.add_argument("--csv", default=None, help="1-minute history in a CSV file")
    s.add_argument("--minutes", default=None, help='pattern for many minute files, such as "data/**/NIFTY.txt"')
    s.add_argument("--vix", default=None, help="the same for India VIX, used for option prices")
    s.add_argument("--futures", default=None, help="the same for the NIFTY future; tests the day-trend setup")
    s.add_argument("--label", choices=("start", "end"), default="end", help="whether a file stamps each minute with its start or its end")
    s.add_argument("--walk", action="store_true", help="also run the walk-forward test (slower)")
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, "reconfigure"):
            out.reconfigure(encoding="utf-8", errors="replace")  # older Windows consoles cannot print the rupee sign
    a = p.parse_args(argv)
    load_env()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from .broker.base import BrokerError

    try:
        a.fn(load_settings(a.config), a)
    except (BrokerError, ValueError) as e:
        sys.exit(f"Error: {e}")
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
