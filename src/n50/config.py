from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass(slots=True)
class Risk:
    capital: float = 20_000.0
    max_risk_share: float = 0.10          # of capital, on one trade
    max_day_loss_share: float = 0.20
    max_losing_trades: int = 3
    trial_day_share: float = 0.10         # of capital, that setups still on trial may lose in a day
    max_open: int = 1
    min_stop_atr: float = 1.0             # stops are never closer than this many 5-minute average ranges
    max_outlay_share: float = 0.90        # of capital, on premium
    slippage_points: float = 0.5          # on the option premium, each way
    last_entry: str = "15:00"
    quiet_from: str = "12:00"             # image 1 marks this hour as low volume
    quiet_to: str = "13:00"
    flat_by: str = "15:20"


@dataclass(slots=True)
class Gate:
    """What paper trading has to show before live orders can be unlocked."""

    win_rate: float = 0.90
    min_trades: int = 50
    min_days: int = 30
    min_profit_factor: float = 1.2
    max_drawdown_share: float = 0.25
    min_skill: float = 0.95               # chance that the paper result is not luck


@dataclass(slots=True)
class Settings:
    mode: str = "paper"
    data_dir: Path = Path("data")
    strategies: tuple[str, ...] = ("swing", "step_scalp", "pullback", "day_trend", "momentum", "order_flow", "stock_block", "mtf", "failed_breakout", "value_area_break", "opening_range", "scalp",
                                   "closing_auction")
    account: tuple[str, ...] = ("swing", "step_scalp", "pullback", "day_trend", "momentum", "stock_block")      # may trade; the rest is only scored. Empty: all
    trade_stocks: bool = True
    min_ratio: float = 2.0
    breadth_need: float = 0.55
    model_iv: float = 0.14
    source: str = "auto"               # live data: upstox, groww, or auto (Upstox when its token is set)
    bench_after: int = 30              # live results that decide whether a new setup may keep trading
    port: int = 8050
    risk: Risk = field(default_factory=Risk)
    gate: Gate = field(default_factory=Gate)
    events: list[dict] = field(default_factory=list)
    rewards: dict[str, float] = field(default_factory=dict)  # target size per strategy, in multiples of the stop


def _fill(cls, d: dict):
    known = {f.name for f in fields(cls)}
    unknown = set(d) - known
    if unknown:
        raise ValueError(f"unknown setting in {cls.__name__.lower()}: {', '.join(sorted(unknown))}")
    return cls(**d)


def load_settings(path: str | Path | None = None) -> Settings:
    p = Path(path) if path else Path("config/settings.toml")
    raw = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    risk, gate = _fill(Risk, raw.pop("risk", {})), _fill(Gate, raw.pop("gate", {}))
    if "data_dir" in raw:
        raw["data_dir"] = Path(raw["data_dir"])
    if "strategies" in raw:
        raw["strategies"] = tuple(raw["strategies"])
    if "account" in raw:
        raw["account"] = tuple(raw["account"])
    s = _fill(Settings, raw)
    s.risk, s.gate = risk, gate
    s.mode = os.environ.get("TRADING_MODE", s.mode)
    if s.mode not in ("paper", "live", "replay"):
        raise ValueError(f"TRADING_MODE must be paper, live or replay, not {s.mode!r}")
    return s


def load_env(path: str | Path = ".env") -> None:
    """Small .env reader. Values already in the environment win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))
