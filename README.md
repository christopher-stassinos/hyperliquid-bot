# hyperliquid_futures_lab

[![CI](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml/badge.svg)](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml)

A local-first Hyperliquid perpetual futures bot with live execution support, SQLite telemetry, a deterministic baseline strategy, and a local Flask dashboard.

## What it does

- Pulls perp metadata, L2 books, mark/oracle pricing, funding, open interest, and day notional volume from Hyperliquid.
- Scores BTC/ETH/SOL perpetuals with a transparent momentum + liquidity + spread strategy.
- Submits real Hyperliquid market orders when a signal passes risk checks and live trading is explicitly enabled.
- Syncs actual account positions from Hyperliquid into SQLite for dashboarding and reports.
- Keeps the existing local GPU worker and training path for offline experimentation over collected perp snapshots.

## Safety model

Execution is hard-gated behind **both** of these conditions:

1. `HYPERLIQUID_ACCOUNT_ADDRESS` and `HYPERLIQUID_SECRET_KEY` are configured.
2. `HYPERLIQUID_LIVE_TRADING=true` is set explicitly.

If either is missing, the bot still collects data and generates signals, but it will not submit orders.

## Environment

Copy `.env.example` into your own environment and set:

- `HYPERLIQUID_ACCOUNT_ADDRESS` to the master wallet address you trade with.
- `HYPERLIQUID_SECRET_KEY` to the private key for that wallet or approved API wallet.
- `HYPERLIQUID_USE_TESTNET=true` if you want testnet.
- `HYPERLIQUID_LIVE_TRADING=true` only when you intentionally want order submission enabled.

## Run

```bash
python -m pip install -r requirements.txt
python collector.py --once
python scanner.py --once
python dashboard.py
```

Open <http://127.0.0.1:5055>.

For continuous collection:

```bash
python collector.py
```

## Offline demo

```bash
python demo.py --reset
python dashboard.py
```

The demo seeds synthetic Hyperliquid-style perp snapshots, simulates an execution response, and runs the GPU worker.

## Tests

```bash
python collector.py --selftest
python scanner.py --selftest
python security_test.py
python gpu_worker.py --selftest
```

## Current limitations

- The baseline strategy is intentionally simple plumbing, not proven alpha.
- This repo submits market orders only; it does not yet manage stop-loss / take-profit legs.
- Hyperliquid account setup, margin, and API-wallet hygiene remain the operator's responsibility.
- The dashboard is telemetry-oriented, not a full execution console.

## Public source documentation

- [Hyperliquid API docs](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api)
- [Hyperliquid Python SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk)
