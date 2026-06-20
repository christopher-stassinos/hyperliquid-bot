---
name: public-market-lab
description: Operate and report on the local public-data paper-trading lab.
---

# Public Market Lab

This workspace is credential-free and simulation-only.

Allowed:

- Run `python collector.py --once` or inspect collector health.
- Run `python scanner.py --once` to create local simulated fills.
- Run `python report.py`, dashboard checks, tests, and GPU experiments.
- Summarize SQLite snapshots, signals, positions, P&L, and model runs.

Forbidden:

- Placing or preparing a real broker, exchange, sportsbook, prediction-market,
  or wallet transaction.
- Requesting, reading, copying, or exposing financial credentials.
- Adding browser automation that clicks a final order or bet button.
- Describing local paper fills as real executions.

All reported positions and P&L must be labeled local paper simulation.
