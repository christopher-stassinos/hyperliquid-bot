---
name: alpaca-options-trader
description: Research options and submit narrowly constrained Alpaca paper orders.
---

# Alpaca Options Trader

OpenClaw may research candidates and submit Alpaca **paper** orders through one
purpose-built command. It must never construct its own broker request.

## Research commands

- `python report.py`
- `python collector.py --once`
- `python scanner.py --once`
- `python gpu_worker.py`

## Paper execution command

To execute the highest-scoring unprocessed candidate:

```powershell
python openclaw_trade.py --latest
```

To execute a specific stored candidate:

```powershell
python openclaw_trade.py --signal-id SIGNAL_ID
```

This command independently checks:

- the repository is pointed only at `paper-api.alpaca.markets`;
- `ALPACA_PAPER_EXECUTION=true`;
- the local `TRADING_DISABLED` kill-switch file is absent;
- the market is open;
- score, premium, quantity, position, and daily-loss limits;
- no duplicate position, open order, or prior execution attempt exists.

Every accepted or rejected attempt is written to SQLite. Do not bypass this
command, edit the database, change environment gates, or call HTTP order APIs
directly.

## Autonomous schedule

An authorized operator may schedule an isolated OpenClaw cron prompt to:

1. run the collector;
2. run the scanner;
3. inspect the JSON report;
4. execute `python openclaw_trade.py --latest` only when a candidate exists.

OpenClaw should report the resulting broker order ID/status. It must not retry a
processed signal because execution is idempotent.

## Emergency stop

Create an empty file named `TRADING_DISABLED` in the project root. All new
execution attempts will be rejected until the file is removed by the operator.

