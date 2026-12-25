# NIFTY 50 multi-timeframe trading system

Signals, paper trading and backtesting for the NIFTY 50 index and its 50 companies, using the Groww Trading API. It buys NIFTY and stock options, works out entry, target and stop-loss, and shows everything on a dashboard that runs on your own computer.

**Status: not profitable. Real orders are locked.** On 12 years of real NIFTY prices it won 37% of its trades and lost ₹108 a trade after charges. See [docs/backtest.md](docs/backtest.md). Use it for the demo, research and paper trading only. It has not yet run against a real Groww account.

The design, the rules taken from each reference video and the test results are in [docs/design.md](docs/design.md).

## Start with the demo (no account needed)

You need Python 3.11 or newer and Git. On Windows, open PowerShell:

```powershell
git clone https://github.com/AK30072002/nifty50-mtf-trading-system.git
cd nifty50-mtf-trading-system
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\n50 demo
```

On Linux or macOS, use `python3 -m venv .venv`, `.venv/bin/pip` and `.venv/bin/n50` instead.

The dashboard opens at http://127.0.0.1:8050 after about half a minute. Prices are made up and run at 60 times real speed. Press Ctrl+C in the terminal to stop. The commands below leave out the `.venv\Scripts\` part.

## Paper trading with real prices

1. Subscribe to the Groww Trading API and create a TOTP token. A static IP is not needed for this.
2. Copy `.env.example` to `.env` and fill in `GROWW_TOTP_TOKEN` and `GROWW_TOTP_SECRET`. Never commit or share this file. Git ignores it.
3. Run `n50 check`. It signs in and reads a few prices. It sends no orders.
4. Run `n50 paper` before 9:15 AM and leave it running until 3:45 PM. The first run downloads history, which takes several minutes.

| Command | What it does |
| --- | --- |
| `n50 demo` | Dashboard on made-up prices |
| `n50 check` | Tests the Groww connection |
| `n50 backfill --days 730` | Downloads 1-minute NIFTY history (`--symbols all` adds the 50 stocks) |
| `n50 backtest --walk` | Tests the strategies on that history, compares them with random entries, and shows what a higher win rate costs |
| `n50 backtest --csv file.csv` | The same on your own 1-minute file |
| `n50 backtest --minutes "folder/**/NIFTY.txt" --vix "folder/**/INDIAVIX.txt"` | Many years of minute files, scaled to today's index level |
| `n50 paper` | Real prices, ₹20,000 of paper money |
| `n50 replay 2027-01-04` | Runs a recorded day again, price by price |
| `n50 report` | Paper results, and what is still missing before real orders unlock |
| `n50 live` | Real orders. Refuses to start until the lock below opens |

## Live footprint charts (optional)

Groww’s documents do not promise trade-by-trade volume, so by default the footprint is an estimate and is labelled as one. For the real thing, open a free Upstox account, create a read-only Analytics Token and put it in `.env` as `UPSTOX_ACCESS_TOKEN`. Then run `pip install -e ".[footprint]"`. Upstox is used for data only, and no code here can place an order with it.

## What unlocks real orders

All of these, measured on paper trades: 90% winning trades, at least 50 trades, at least 30 trading days, ₹1.20 earned per ₹1 lost, and a deepest fall under 25% of capital. After that you also need:

- `TRADING_MODE=live` and `LIVE_ORDERS_ENABLED=true` in `.env`
- a static IP registered with Groww
- your approval on the dashboard for each order

The limits are in [config/settings.toml](config/settings.toml). Lowering them removes the protection they are there for.

## Three rules the code keeps

1. Only a closed candle can approve an entry. A running candle can fill an approved entry, cancel it or close the trade.
2. Demo, backtest, replay, paper and live share the same signal and trade code. Where the order of events inside a candle is unknown, the worst order is assumed.
3. Real orders stay off by default.

## Where things are

| Folder | Contents |
| --- | --- |
| `src/n50/market` | Market hours, holidays, running and closed candles, NIFTY 50 list |
| `src/n50/signals` | Patterns, one engine per timeframe, confirmation steps, strategies |
| `src/n50/context` | 50-stock breadth, options and Greeks, footprint, news |
| `src/n50/risk` | Charges, probabilities, the live lock |
| `src/n50/trade` | Entries, exits, position size, paper fills |
| `src/n50/broker` | Groww, Upstox data, rate limits, real orders, made-up market |
| `src/n50/research` | Backtest, walk-forward, win-rate study |
| `src/n50/app` | Engine and dashboard |

Run the tests with `python -m pytest`.

## Keep up to date

- Holidays are entered for 2026 and 2027 in `src/n50/market/clock.py`.
- NIFTY 50 members and weights are a December 2026 snapshot in `src/n50/data/nifty50.csv`. Update it after each index review.
- Charges are Groww’s December 2026 prices in `src/n50/risk/costs.py`.

The reference videos are not stored here because they belong to other people. This project is for research. It is not financial advice, and trading derivatives can lose money.
