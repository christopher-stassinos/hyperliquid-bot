---
name: hyperliquid-futures-operator
description: Safely inspect and operate the Hyperliquid futures bot.
---

# Hyperliquid Futures Operator

This workspace can submit **real leveraged orders**. It is not credential-free and is not simulation-only.

Safe without confirmation:
- Run collectors, reports, dashboard checks, tests, and offline GPU experiments.
- Inspect configuration while never displaying wallet secrets.
- Run `scanner.py --selftest`; this uses fixtures and does not contact the venue.

Requires explicit operator confirmation immediately before execution:
- Run `scanner.py --once` or any continuous scanner when live trading could be enabled.
- Submit, cancel, close, or modify any venue order.
- Change testnet to mainnet or enable `HYPERLIQUID_LIVE_TRADING`.

Safety rules:
- Use an API wallet, never a main-wallet private key.
- Default to testnet and minimum size.
- Treat HTTP 200 as transport success only; inspect every venue status.
- Verify entry, reduce-only stop, close, and cancel paths on testnet first.
- `touch HALT` blocks new submissions. Remove it only with explicit confirmation.
- Never print, copy, or commit `.env` or private keys.
