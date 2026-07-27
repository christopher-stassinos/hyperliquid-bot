# hyperliquid_futures_lab

## Paper market maker (current default)

The bot now defaults to an **offline, inventory-aware paper market maker**. It places no venue orders. The live `scanner.py` path explicitly refuses `HYPERLIQUID_STRATEGY=market_maker`; this prevents the old taker-momentum executor from being mistaken for the new maker.

```bash
pip install -r requirements.txt
python paper_mm.py --steps 5000 --seed 42
python dashboard.py
```

Paper reports are written to `artifacts/paper_mm_report.json` and shown on the local dashboard. The simulator:

- quotes post-only prices outside the observed best bid/ask;
- obeys Hyperliquid's five-significant-figure and `szDecimals` price rules;
- floors quote sizes and rejects sub-$10 notionals;
- skews reservation price against inventory;
- suppresses risk-increasing quotes at the inventory cap;
- widens for measured short-term volatility;
- stops catching a directional market after the trend guard engages;
- requires the next observed book to trade fully through a quote before simulating a fill;
- charges a conservative positive maker fee instead of assuming a rebate;
- includes funding, mark-to-market equity, and drawdown;
- cancels/replaces every quote each step;
- writes `HALT` and stops quoting at the daily-loss threshold.

The included seed-42 stress run is profitable in the range and shock scenarios but loses in persistent trends. Aggregate expectancy is currently negative under the conservative fill model. That is a useful failure, not a result to hide: this build is ready for **human paper testing**, not testnet or real-money use. No configuration or UI claim should call it profit-proven.

### Paper verification

```bash
python -m pytest tests/test_market_maker.py -q
python paper_mm.py --selftest
```

All generated fills are simulated. No network, wallet, or exchange client is used by the paper harness.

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
