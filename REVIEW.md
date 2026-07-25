# Safety review

This review covers commit `c6bcc34` before remediation. The strategy has not demonstrated positive expectancy; the issues below are execution-safety defects, not an endorsement of trading it.

## Critical findings

### 1. Daily-loss breaker omitted realized losses

`scanner.py` summed only `unrealized_pnl` from current positions. `sync_positions()` replaces that table, so closing a loss erased it. `user_fills()` existed but was unused and there was no fill ledger.

**Impact:** repeated realized losses or liquidation losses could continue while `MAX_DAILY_LOSS` never triggered.

**Fix:** persist deduplicated venue fills, sum today's UTC `closedPnl`, and combine it with current unrealized P&L. Regression: `test_realized_daily_loss_blocks_new_orders`.

### 2. Risk state was stale throughout a watchlist scan

Open symbols and exposure were read once before the loop and not updated after accepted entries.

**Impact:** with a one-position cap, several symbols could all pass against the same zero-position snapshot.

**Fix:** project accepted orders into `open_symbols` and total notional immediately; add a one-order-per-scan default. Regression: `test_position_cap_updates_after_each_accepted_order`.

### 3. HTTP-success venue rejections were recorded as executions

Hyperliquid reports application errors inside an HTTP 200 response. The caller appended every response to `orders`, while storage could label an error but returned no acceptance decision.

**Impact:** insufficient-margin and other rejected orders corrupted local exposure assumptions.

**Fix:** central `response_status()` parser; only accepted `filled` or `resting` statuses count as orders. Regression: `test_http_200_venue_rejection_is_not_an_order`.

### 4. No protective exit path

Every strategy signal opened risk; there was no stop, close, or cancellation adapter.

**Impact:** positions could remain open indefinitely or until manual intervention/liquidation.

**Fix:** accepted entries create reduce-only market-trigger stops; client now exposes explicit close and cancel methods. Stop payload regression: `test_protective_stop_is_reduce_only`. Venue round-trip remains a mandatory testnet gate.

### 5. Leverage update result was ignored

`ensure_leverage()` was fire-and-forget before `market_open()`.

**Impact:** an order could execute at stale leverage after an update rejection.

**Fix:** fail closed unless the update response has top-level status `ok`. Regression: `test_leverage_rejection_prevents_market_open`.

### 6. Missing order-book data produced a perfect spread

When bid, ask, or mid was absent, spread became `0.0`, maximizing spread quality.

**Impact:** degraded data became more likely to trade.

**Fix:** reject absent, zero, or crossed book data in both the adapter and strategy. Regression: `test_missing_book_data_is_rejected_not_scored_as_perfect`.

### 7. LLM confidence could create executable alpha

The 70/30 blend could raise a deterministic score above the configured threshold.

**Impact:** ungrounded model output could open a leveraged position.

**Fix:** LLM confidence is now a `[0,1]` multiplier, so it can only retain, reduce, or veto deterministic conviction. Regression: `test_llm_cannot_raise_deterministic_score`.

### 8. Agent instructions falsely claimed simulation-only operation

`openclaw/SKILL.md` called `scanner.py --once` safe and simulated despite its live-order path.

**Impact:** an automation agent could trade mainnet under a false safety assumption.

**Fix:** instructions now identify live risk and require explicit confirmation for scanner/order/network operations.

## High findings

### 9. Mainnet was the default

A missing or typoed testnet variable selected mainnet.

**Fix:** testnet defaults true in code and `.env.example`.

### 10. `.env` was never loaded

The README instructed users to configure `.env`, but no dotenv loader or dependency existed.

**Impact:** documented safety and sizing settings were silently ignored.

**Fix:** `python-dotenv` loads before module-level `CONFIG` construction and is included in requirements.

## Additional controls

- `MAX_LEVERAGE=5`
- `MAX_OPEN_POSITIONS=1`
- `MAX_ORDERS_PER_SCAN=1`
- `MAX_TOTAL_NOTIONAL_USD=1500`
- `STOP_LOSS_PCT=0.02`
- `touch HALT` emergency entry freeze

These defaults are conservative guesses, not financial advice. Operators must set limits appropriate to their own loss tolerance.

## Required operator actions

1. Rotate any key ever exposed or committed; use an API wallet rather than a main-wallet key.
2. Install updated dependencies.
3. Collect several weeks of data and prove out-of-sample expectancy after costs.
4. Exercise entry, stop, cancellation, and close round trips on testnet at minimum size.
5. Only then consider intentionally selecting mainnet.
