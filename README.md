# alpaca_options_lab

[![CI](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml/badge.svg)](https://github.com/christopher-stassinos/alpaca_options_lab/actions/workflows/ci.yml)

A local-first, GPU-assisted options research and Alpaca paper-trading lab.

## Resume summary

- Collects underlying and option-chain snapshots from Alpaca.
- Screens liquid SPY/QQQ/IWM/AAPL/NVDA contracts using spread, delta, open
  interest, premium, and momentum constraints.
- Supports a swappable deterministic or local-GPU/LLM research strategy.
- Trains a small CUDA model on accumulated, time-ordered market snapshots.
- Displays broker truth, research candidates, dataset health, and GPU telemetry.
- Includes a constrained OpenClaw skill for reports, alerts, and experiment
  orchestration.
- Uses SQLite, automated tests, GitHub Actions, and a local Flask dashboard.

## Safety architecture

This project cannot target Alpaca's live trading endpoint. `Config` raises an
error unless the URL is exactly:

`https://paper-api.alpaca.markets`

Order submission is additionally disabled unless
`ALPACA_PAPER_EXECUTION=true`. The default, tests, dashboard, GPU worker, and
OpenClaw skill all leave this gate off.

LLMs and GPU models generate research scores only. A deterministic risk module
controls premium, quantity, score, position count, and daily-loss limits.

## Real GPU use

The Mac mini can run `collector.py` continuously and copy/serve the SQLite
dataset to the RTX workstation. The GPU worker trains a compact model on
time-ordered snapshots and writes a versioned artifact. As the dataset grows,
the worker can be expanded to:

- predict next-session direction and realized volatility;
- identify volatility-surface anomalies;
- rank option contracts in batches;
- embed and classify market news;
- run walk-forward hyperparameter searches.

The RTX 3080 is therefore a research accelerator, not a broker credential
holder.

## OpenClaw use

OpenClaw is optional. The included [`openclaw/SKILL.md`](openclaw/SKILL.md)
supports collector health, reports, GPU-job orchestration, and one narrowly
scoped Alpaca paper-execution command:

```powershell
python openclaw_trade.py --latest
```

The bridge rechecks the market clock, account equity, daily loss, score,
premium, quantity, positions, open orders, idempotency, execution gate, paper
domain, and local kill switch before submitting. Every accepted or rejected
attempt is audited in SQLite.

Create `TRADING_DISABLED` in the project root for an immediate execution stop.
OpenClaw cannot call the broker endpoint directly or switch to live trading.

## Setup

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set Alpaca **paper** credentials in the environment:

```powershell
$env:ALPACA_API_KEY="..."
$env:ALPACA_SECRET_KEY="..."
```

Keep execution disabled while collecting:

```powershell
$env:ALPACA_PAPER_EXECUTION="false"
python collector.py --once
python scanner.py --once
python dashboard.py
```

Open <http://127.0.0.1:5055>.

For a credential-free portfolio preview using clearly labeled synthetic data:

```powershell
python demo.py --reset
python dashboard.py
```

Only after reviewing candidates and risk behavior should you deliberately
enable Alpaca paper orders:

```powershell
$env:ALPACA_PAPER_EXECUTION="true"
python scanner.py --once
```

This still cannot place a live order.

## GPU worker

```powershell
python -m pip install -r requirements-gpu.txt
python gpu_worker.py --selftest
python gpu_worker.py --epochs 200
```

Real training refuses to begin until at least eight labeled time-ordered
snapshots exist.

## Tests

```powershell
python collector.py --selftest
python scanner.py --selftest
python security_test.py
python gpu_worker.py --selftest
```

Self-tests are offline and never contact Alpaca or submit orders.

## Architecture

```text
Mac mini collector -> SQLite snapshots -> RTX GPU training/inference
                              |
                              v
                    deterministic strategy/risk
                              |
                              v
                  Alpaca PAPER API (optional gate)

OpenClaw -> reports / alerts / GPU jobs only
```

## Current limitations

- Historical option data from Alpaca begins in February 2024.
- Indicative options data may differ from an OPRA subscription.
- The baseline momentum strategy is transparent plumbing, not proven alpha.
- Live trading is intentionally out of scope.

## Official references

- [Options trading](https://docs.alpaca.markets/us/docs/options-trading-overview)
- [Option chain snapshots](https://docs.alpaca.markets/reference/optionchain)
- [Historical option data](https://docs.alpaca.markets/us/docs/historical-option-data)
- [Paper trading](https://docs.alpaca.markets/docs/paper-trading)
- [Multi-leg paper options](https://docs.alpaca.markets/us/v1.1/changelog/multi-leg-level-3-options-trading-in-paper)
