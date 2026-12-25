"""The only file that talks to Groww. Uses the official growwapi package.

Sign-in uses a TOTP token and secret from .env, so no daily approval is needed. Order calls need
a static IP registered with Groww; prices, history and paper trading do not.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import Callable

from ..context.options import Contract
from ..market.clock import IST, hours_for, in_session, ist_date
from ..market.model import ClosedCandle, Tick
from .base import BrokerError, Fill, OutcomeUnknown, Quote
from .ratelimit import groww_limits

log = logging.getLogger("n50.groww")

_INTERVAL = {1: ("1minute", 30), 3: ("3minute", 30), 5: ("5minute", 30), 15: ("15minute", 90), 60: ("1hour", 180), 1440: ("1day", 180)}
_DONE = {"EXECUTED", "COMPLETED", "FILLED", "DELIVERY_AWAITED"}
_DEAD = {"REJECTED", "CANCELLED", "FAILED"}


def _tick(x: float, up: bool) -> float:
    n = x / 0.05
    return round((int(n + 0.9999) if up else int(n + 0.0001)) * 0.05, 2)


class Groww:
    def __init__(self, api=None, limits=None, sleep=time.sleep):
        self.api = api
        self.limits = limits or groww_limits()
        self._sleep = sleep
        self._instruments = None
        self._feed = None
        self._login_lock = threading.Lock()

    # -- sign-in and requests ------------------------------------------------------
    def login(self) -> None:
        from growwapi import GrowwAPI

        token, secret = os.environ.get("GROWW_TOTP_TOKEN"), os.environ.get("GROWW_TOTP_SECRET")
        key, key_secret = os.environ.get("GROWW_API_KEY"), os.environ.get("GROWW_API_SECRET")
        self.limits["token"].acquire()
        if token and secret:
            import pyotp

            access = GrowwAPI.get_access_token(api_key=token, totp=pyotp.TOTP(secret).now())
        elif key and key_secret:
            access = GrowwAPI.get_access_token(api_key=key, secret=key_secret)
        else:
            raise BrokerError("Groww sign-in details are missing. Fill in GROWW_TOTP_TOKEN and GROWW_TOTP_SECRET in .env")
        self.api = GrowwAPI(access)

    def _call(self, group: str, fn_name: str, *, urgent: bool = False, changes: bool = False, **kw):
        """One place for limits, retries and error types. Requests that change something are never retried."""
        tries = 1 if changes else 4
        for n in range(tries):
            self.limits[group].acquire(urgent=urgent)
            try:
                return getattr(self.api, fn_name)(timeout=10, **kw)
            except Exception as e:
                kind = type(e).__name__
                if "RateLimit" in kind:
                    self.limits[group].back_off(2.0 * (n + 1))
                    if not changes:
                        continue
                    raise BrokerError("Groww refused the request because of its rate limit") from e
                if "Authentication" in kind and not changes and n == 0:
                    with self._login_lock:
                        self.login()
                    continue
                unclear = "Timeout" in kind or "Connection" in kind or getattr(e, "code", "") in ("500", "502", "503", "504", "GA000", "GA003")
                if changes and unclear:
                    raise OutcomeUnknown(f"{fn_name}: {kind}") from e
                if unclear and n + 1 < tries:
                    self._sleep(0.5 * 2 ** n)
                    continue
                raise BrokerError(f"{fn_name} failed: {kind}: {e}") from e
        raise BrokerError(f"{fn_name} failed after {tries} tries")

    # -- instruments ------------------------------------------------------------------
    @property
    def instruments(self):
        if self._instruments is None:
            self._instruments = self.api.get_all_instruments()
        return self._instruments

    def _cash(self, symbol: str) -> dict:
        d = self.instruments
        r = d[(d.exchange == "NSE") & (d.segment == "CASH") & (d.trading_symbol == symbol)]
        if r.empty:
            raise BrokerError(f"{symbol} is not in Groww's instrument list")
        if "series" in r and (r.series == "EQ").any():
            r = r[r.series == "EQ"]
        return r.iloc[0].to_dict()

    def near_future(self, underlying: str, on: date) -> dict:
        d = self.instruments
        r = d[(d.exchange == "NSE") & (d.segment == "FNO") & (d.underlying_symbol == underlying) & (d.instrument_type == "FUT")]
        r = r[r.expiry_date.astype(str) >= on.isoformat()].sort_values("expiry_date")
        if r.empty:
            raise BrokerError(f"no futures contract found for {underlying}")
        return r.iloc[0].to_dict()

    def lot_size(self, trading_symbol: str) -> int:
        d = self.instruments
        r = d[(d.segment == "FNO") & (d.trading_symbol == trading_symbol)]
        if r.empty:
            raise BrokerError(f"{trading_symbol} is not in Groww's instrument list")
        return int(r.iloc[0].lot_size)

    # -- market data --------------------------------------------------------------------
    def quote(self, symbol: str, segment: str = "CASH") -> Quote:
        q = self._call("live", "get_quote", trading_symbol=symbol, exchange="NSE", segment=segment)
        d = q.get("depth") or {}
        first = lambda side: next((x["price"] for x in d.get(side) or [] if x.get("price")), None)  # noqa: E731
        ts = q.get("last_trade_time")
        return Quote(symbol, ts / 1000 if ts else time.time(), float(q["last_price"]), q.get("volume"),
                     q.get("last_trade_quantity"), q.get("bid_price") or first("buy"), q.get("offer_price") or first("sell"),
                     q.get("open_interest"), q.get("previous_open_interest"))

    def candles(self, symbol: str, minutes: int, start: float, end: float, segment: str = "CASH",
                groww_symbol: str | None = None) -> list[ClosedCandle]:
        """Closed candles only. A candle that is still running is dropped."""
        name, days = _INTERVAL[minutes]
        sym = groww_symbol or self._cash(symbol)["groww_symbol"]
        out: dict[int, ClosedCandle] = {}
        a = datetime.fromtimestamp(start, IST)
        stop = datetime.fromtimestamp(end, IST)
        now = time.time()
        while a < stop:
            b = min(a + timedelta(days=days - 1), stop)
            r = self._call("other", "get_historical_candles", exchange="NSE", segment=segment, groww_symbol=sym,
                           start_time=a.strftime("%Y-%m-%d %H:%M:%S"), end_time=b.strftime("%Y-%m-%d %H:%M:%S"),
                           candle_interval=name)
            for k in r.get("candles") or []:
                t = self._ts(k[0])
                e = t + minutes * 60
                if minutes < 1440:
                    if not in_session(t, segment):
                        continue
                else:
                    t, e = hours_for(ist_date(t)).open, hours_for(ist_date(t)).cash_close
                if e > now or None in k[1:5]:
                    continue
                out[t] = ClosedCandle(symbol, f"{minutes}m", t, e, *map(float, k[1:5]), float(k[5] or 0),
                                      float(k[6]) if len(k) > 6 and k[6] is not None else None)
            a = b
        return [out[t] for t in sorted(out)]

    @staticmethod
    def _ts(x) -> int:
        if isinstance(x, (int, float)):
            return int(x // 1000 if x > 1e11 else x)
        d = datetime.fromisoformat(str(x))
        return int((d if d.tzinfo else d.replace(tzinfo=IST)).timestamp())

    def expiries(self, underlying: str) -> list[date]:
        d = self.instruments
        r = d[(d.exchange == "NSE") & (d.segment == "FNO") & (d.underlying_symbol == underlying) & (d.instrument_type == "CE")]
        today = date.today().isoformat()
        return sorted({date.fromisoformat(str(x)[:10]) for x in r.expiry_date if str(x)[:10] >= today})

    def option_chain(self, underlying: str, expiry: date) -> list[Contract]:
        """Groww's chain has no bid or ask, so the chosen contract is quoted separately before use."""
        r = self._call("live", "get_option_chain", exchange="NSE", underlying=underlying, expiry_date=expiry.isoformat())
        end = hours_for(expiry).expiring_close
        out, lot = [], None
        for k, legs in (r.get("strikes") or {}).items():
            for side in ("CE", "PE"):
                x = legs.get(side)
                if not x or not x.get("ltp"):
                    continue
                lot = lot or self.lot_size(x["trading_symbol"])
                g = x.get("greeks") or {}
                iv = g.get("iv")
                out.append(Contract(x["trading_symbol"], underlying, float(k), side == "CE", end, lot, float(x["ltp"]),
                                    oi=float(x.get("open_interest") or 0), volume=float(x.get("volume") or 0),
                                    iv=iv / 100 if iv else None, delta=g.get("delta"), gamma=g.get("gamma")))
        return out

    def stream(self, symbols: list[str], on_tick: Callable[[Tick], None], on_status: Callable[[str], None] = lambda s: None) -> None:
        """Index and stock prices by websocket. Volume is used when Groww sends it, which its documents do not promise."""
        from growwapi import GrowwFeed

        self._feed = feed = GrowwFeed(self.api)
        names: dict[str, str] = {}
        stocks, index = [], []
        for s in symbols:
            r = self._cash(s)
            tok = str(r["exchange_token"])
            names[tok] = s
            (index if s == "NIFTY" else stocks).append({"exchange": "NSE", "segment": "CASH", "exchange_token": tok})
        seen: dict[str, float] = {}

        def push(getter, field):
            def cb(meta):
                try:
                    data = getter()
                    for tok, v in _leaves(data):
                        s = names.get(str(tok))
                        if not s or not v or not v.get(field):  # an empty message arrives as zeros
                            continue
                        ts = float(v.get("tsInMillis") or 0) / 1000 or time.time()
                        if seen.get(s) == (ts, v[field]):
                            continue
                        seen[s] = (ts, v[field])
                        on_tick(Tick(s, ts, float(v[field]), v.get("volume") or None, recv_ts=time.time()))
                except Exception:
                    log.exception("bad price message")
            return cb

        if index:
            feed.subscribe_index_value(index, on_data_received=push(feed.get_index_value, "value"))
        if stocks:
            feed.subscribe_ltp(stocks, on_data_received=push(feed.get_ltp, "ltp"))
        on_status("connected")
        threading.Thread(target=feed.consume, name="groww-feed", daemon=True).start()

    def stop(self) -> None:
        self._feed = None  # the SDK's feed thread ends with the program

    # -- orders -----------------------------------------------------------------------------
    def _wait(self, order_id: str, ref: str, seconds: float) -> dict:
        d: dict = {}
        for _ in range(max(1, int(seconds / 0.5))):
            d = self._call("other", "get_order_detail", urgent=True, segment="FNO", groww_order_id=order_id)
            if str(d.get("order_status", "")).upper() in _DONE | _DEAD:
                break
            self._sleep(0.5)
        return d

    def _send(self, contract: Contract, qty: int, side: str, limit: float, ref: str, wait: float) -> Fill:
        if not re.fullmatch(r"(?=.{8,20}$)[A-Za-z0-9]+(-[A-Za-z0-9]+){0,2}", ref):
            raise BrokerError(f"bad order reference {ref!r}")
        try:
            r = self._call("orders", "place_order", urgent=side == "SELL", changes=True, validity="DAY", exchange="NSE",
                           order_type="LIMIT", product="NRML", quantity=qty, segment="FNO", trading_symbol=contract.symbol,
                           transaction_type=side, order_reference_id=ref, price=limit)
        except OutcomeUnknown:
            # Never send twice. Ask Groww whether the first request arrived.
            self._sleep(1.0)
            r = self._call("other", "get_order_status_by_reference", urgent=True, segment="FNO", order_reference_id=ref)
        oid = r["groww_order_id"]
        d = self._wait(oid, ref, wait)
        if str(d.get("order_status", "")).upper() not in _DONE | _DEAD:
            try:
                self._call("orders", "cancel_order", urgent=True, changes=True, groww_order_id=oid, segment="FNO")
            except BrokerError as e:
                log.warning("cancel failed: %s", e)
            d = self._wait(oid, ref, 5)
        return Fill(oid, int(d.get("filled_quantity") or 0), float(d.get("average_fill_price") or 0), str(d.get("order_status", "")))

    def buy(self, contract: Contract, qty: int, limit: float, ref: str) -> Fill:
        return self._send(contract, qty, "BUY", _tick(limit, True), ref, 5)

    def sell(self, contract: Contract, qty: int, limit: float, ref: str) -> Fill:
        return self._send(contract, qty, "SELL", max(0.05, _tick(limit, False)), ref, 3)

    def protect(self, contract: Contract, qty: int, stop: float, target: float, ref: str) -> str:
        """A stop and target held at Groww, in case this computer or its connection fails.

        The stop is a stop-limit order with room below the trigger, because the exchange does not
        take stop-market orders on options. A sudden jump can still pass it.
        """
        stop = max(0.10, _tick(stop, False))
        r = self._call("orders", "create_smart_order", urgent=True, changes=True, smart_order_type="OCO", reference_id=ref,
                       segment="FNO", trading_symbol=contract.symbol, quantity=qty, product_type="NRML", exchange="NSE",
                       duration="DAY", net_position_quantity=qty, transaction_type="SELL",
                       target={"trigger_price": f"{_tick(target, True):.2f}", "order_type": "LIMIT", "price": f"{_tick(target * 0.99, False):.2f}"},
                       stop_loss={"trigger_price": f"{stop:.2f}", "order_type": "SL", "price": f"{max(0.05, _tick(stop * 0.90, False)):.2f}"})
        return r["smart_order_id"]

    def cancel_protection(self, order_id: str) -> str:
        r = self._call("orders", "cancel_smart_order", urgent=True, changes=True, segment="FNO", smart_order_type="OCO", smart_order_id=order_id)
        return str(r.get("status", ""))

    def positions(self) -> dict[str, int]:
        r = self._call("other", "get_positions_for_user", urgent=True, segment="FNO")
        return {p["trading_symbol"]: int(p.get("quantity") or 0) for p in r.get("positions") or []}


def _leaves(d):
    """Walks {exchange: {segment: {token: values}}} whatever wrapper the SDK puts around it."""
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict) and ("ltp" in v or "value" in v):
                yield k, v
            else:
                yield from _leaves(v)
