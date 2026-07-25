# hyperliquid_futures_lab

[![CI](https://github.com/christopher-stassinos/hyperliquid-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/christopher-stassinos/hyperliquid-bot/actions/workflows/ci.yml)

Local-first Hyperliquid perpetual-futures research and execution bot with SQLite telemetry, deterministic signals, realized-P&L risk accounting, venue-response validation, and protective stops.

> **Unproven strategy:** this is execution plumbing, not proven alpha or financial advice. Collect data and validate out-of-sample expectancy before risking funds.

## Safety model

- **Testnet is the default.** Mainnet requires `HYPERLIQUID_USE_TESTNET=false`.
- Execution requires wallet credentials **and** `HYPERLIQUID_LIVE_TRADING=true`.
- Use a Hyperliquid **API wallet**, never your main-wallet private key. API wallets can trade but cannot withdraw.
- `.env` is loaded automatically by `python-dotenv` and remains gitignored.
- Realized fill P&L plus open unrealized P&L drives the UTC daily-loss breaker.
- Position count, total notional, and per-scan order limits update after every accepted order.
- HTTP 200 is not treated as acceptance; nested venue statuses are validated.
- Every accepted entry receives a reduce-only 2% stop by default.
- Missing/crossed market data is rejected rather than assigned a favorable spread.
- LLM research can only reduce/veto a deterministic score; it cannot elevate one above threshold.
- Creating a `HALT` file blocks all new order submissions immediately.

## Setup

```bash
python -m pip install -r requirements.txt
cp .env.example .env
```

Configure `.env`, starting with testnet and minimum size. Do not commit it.

## Run

Safe fixture tests:

```bash
pytest -q
python scanner.py --selftest
```

Collection and dashboard:

```bash
python collector.py --once
python collector.py
python dashboard.py
```

`python scanner.py --once` can submit real orders when credentials and the live flag are present. Confirm the active network and limits first.

Emergency halt:

```bash
touch HALT
```

Remove `HALT` only when intentionally resuming entries.

## Deployment gate

1. Run `collector.py` for several weeks.
2. Test the strategy on data not used for tuning.
3. Establish positive expectancy after fees, funding, and slippage.
4. On testnet, verify entry, reduce-only stop, cancellation, and close round trips.
5. Start at minimum size and set limits to losses you can absorb.

Defaults are deliberately conservative guesses: leverage capped at 5x, one position, one order per scan, 2% stop, and `$1,500` total notional. They are not personalized recommendations.

## Tests

```bash
pytest -q
python collector.py --selftest
python scanner.py --selftest
python security_test.py
python gpu_worker.py --selftest
```

## Known limitation

Trigger-order and cancellation payloads are covered by unit tests and match Hyperliquid SDK conventions, but have not been exercised against the venue from this environment. Validate them on testnet before mainnet use.

## Documentation

- [Hyperliquid API](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api)
- [Hyperliquid Python SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk)
