# NIFTY 50 multi-timeframe trading system

Signals, trade plans and paper trading for the NIFTY 50 index and its 50 companies, using the Groww Trading API.

**Status: design proposal, waiting for approval.** This repository holds the design and setup files only. There is no trading code yet, and nothing here can place an order.

## Read this first

[docs/proposal.md](docs/proposal.md) covers the requirements taken from the reference videos and images, the Groww API limits, the architecture, the running-candle rules and the build order.

## Three rules the code must keep

1. Only a closed candle can approve an entry. A running candle can fill an approved entry, cancel it or close the trade.
2. Backtest, paper and live share the same signal code. Where the order of events inside a candle is unknown, the backtest assumes the worst.
3. Real orders stay off by default.

## Credentials

Copy `.env.example` to `.env` and fill it in on your own machine. Git ignores `.env`. Never commit keys, tokens or TOTP secrets.

The reference videos are not stored here because they belong to other people.

This project is for research. It is not financial advice, and trading derivatives can lose money.
