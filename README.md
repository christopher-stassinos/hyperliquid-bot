# public_market_lab

[![CI](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml/badge.svg)](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml)

A local-first, GPU-assisted market research and paper-trading lab. The GitHub
repository keeps its original portfolio URL, but the runtime no longer depends
on Alpaca or any brokerage account.

## What it does

- Collects credential-free stock data from Yahoo public endpoints and delayed
  option chains from Cboe's public endpoint.
- Collects BTC, ETH, and SOL ticker data from Kraken's public API.
- Stores time-series snapshots locally in SQLite.
- Screens options with transparent momentum, liquidity, spread, delta, and
  premium constraints.
- Simulates pessimistic fills in a local paper ledger and shows exact invested
  capital, current value, and unrealized P&L.
- Trains a compact CUDA model on accumulated time-ordered snapshots.
- Offers a swappable deterministic or local Ollama research strategy.
- Displays data health, candidates, paper positions, P&L, and GPU telemetry in
  a local Flask dashboard.

## Safety model

There is no broker client in this repository. The public data adapter has only
GET requests. It contains no order endpoint, wallet support, API credentials,
or live-trading switch.

Every fill exists only in the local `paper_positions` SQLite table. The
security test scans the Python source for forbidden broker-order surfaces.

Public feeds can be delayed, incomplete, rate-limited, or changed by their
operators. This project is for research and portfolio demonstration, not
investment advice or production execution.

## Run

```powershell
python -m pip install -r requirements.txt
python collector.py --once
python scanner.py --once
python dashboard.py
```

Open <http://127.0.0.1:5055>.

For continuous collection:

```powershell
python collector.py
```

Or launch the collector and dashboard together:

```powershell
.\run.ps1
```

No account, KYC, wallet, secret, or `.env` file is required.

## Offline demo

```powershell
python demo.py --reset
python dashboard.py
```

The demo seeds synthetic snapshots, opens local simulated option positions, and
runs the GPU worker.

## GPU worker

```powershell
python -m pip install -r requirements-gpu.txt
python gpu_worker.py --selftest
python gpu_worker.py --readiness
python gpu_worker.py --epochs 200
```

The GPU self-test uses synthetic rows and proves CUDA/PyTorch execution only.
Real training requires at least 64 labeled, time-separated underlying rows;
500+ are recommended for the first useful experiment. With eight assets and a
five-minute collection interval, 64 rows takes about 45 minutes and 500 rows
takes roughly 5.5 hours.

The Mac mini can collect into SQLite continuously. The RTX workstation can
receive a consistent copy of that database and train locally. Stored memory
remains in the SQLite database and model artifacts, not inside the GPU.

Create a safe SQLite snapshot while the collector is running:

```powershell
python -c "import sqlite3; s=sqlite3.connect('options_lab.db'); d=sqlite3.connect('options_lab.snapshot.db'); s.backup(d); d.close(); s.close()"
```

Transfer `options_lab.snapshot.db` to the GPU server, rename it to
`options_lab.db` inside the project directory, then run readiness and training.

## Tests

```powershell
python collector.py --selftest
python scanner.py --selftest
python security_test.py
python gpu_worker.py --selftest
```

The self-tests are offline. A separate bounded `python collector.py --once`
checks the current public endpoints.

## Architecture

```text
Yahoo public stocks/options ----\
                                 -> SQLite -> strategy -> risk -> local paper ledger
Kraken public crypto -----------/                         |
                                                          v
Mac mini collector -> dataset copy -> RTX training -> dashboard/OpenClaw reports
```

## Current limitations

- Yahoo's chart endpoint is an unofficial public interface and may change.
- Cboe option-chain payloads are delayed and can be several megabytes each.
- Kraken supplies crypto spot data, not equity options.
- The baseline strategy is plumbing for experimentation, not demonstrated edge.
- Real-money execution is intentionally absent.

## Public source documentation

- [Yahoo Finance](https://finance.yahoo.com/)
- [Cboe delayed quotes](https://www.cboe.com/delayed_quotes/)
- [Kraken public REST API](https://docs.kraken.com/api/docs/rest-api/get-ticker-information/)
