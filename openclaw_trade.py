"""Narrow OpenClaw execution bridge for Alpaca PAPER orders only."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from alpaca_client import AlpacaClient
from config import CONFIG, Config
from models import Signal
from risk import approve
from store import Store

KILL_SWITCH = Path("TRADING_DISABLED")


def _client_order_id(signal_id: int, symbol: str) -> str:
    digest = hashlib.sha256(f"{signal_id}:{symbol}".encode()).hexdigest()[:12]
    return f"openclaw-paper-{signal_id}-{digest}"


def execute_signal(
    signal_id: int | None = None, cfg: Config = CONFIG, store=None, client=None,
) -> dict:
    cfg.assert_paper_only()
    if KILL_SWITCH.exists():
        return {"ok": False, "submitted": False, "reason": "kill switch active"}
    if not cfg.paper_execution:
        return {"ok": False, "submitted": False, "reason": "paper execution gate is OFF"}
    if not cfg.configured:
        return {"ok": False, "submitted": False, "reason": "paper credentials missing"}
    own_store = store is None
    store = store or Store(cfg.db_path)
    client = client or AlpacaClient(cfg)
    try:
        row = store.signal_by_id(signal_id) if signal_id else store.latest_candidate()
        if not row:
            return {"ok": False, "submitted": False, "reason": "candidate not found"}
        previous = store.execution_for_signal(row["id"])
        if previous:
            return {
                "ok": previous["approved"] == 1, "submitted": False,
                "reason": "signal already processed", "attempt": previous,
            }
        order_id = _client_order_id(row["id"], row["option_symbol"])
        signal = Signal(
            row["underlying"], row["option_symbol"], row["action"], row["score"],
            row["premium"], row["quantity"], row["thesis"], row["strategy"],
        )
        account = client.account()
        clock = client.clock()
        positions = client.positions()
        open_orders = client.orders(status="open", limit=100)
        equity = float(account.get("equity") or 0)
        last_equity = float(account.get("last_equity") or equity)
        day_pnl = equity - last_equity
        approved, reason = approve(cfg, signal, len(positions), day_pnl)
        if not clock.get("is_open"):
            approved, reason = False, "market is closed"
        if any(x.get("symbol") == signal.option_symbol for x in positions):
            approved, reason = False, "option position already open"
        if any(x.get("symbol") == signal.option_symbol for x in open_orders):
            approved, reason = False, "option order already open"
        if not approved:
            store.execution_attempt(row["id"], order_id, False, reason)
            return {"ok": False, "submitted": False, "reason": reason}
        response = client.submit_paper_order(
            signal.option_symbol, signal.quantity, signal.premium / 100, order_id
        )
        store.execution_attempt(
            row["id"], order_id, True, "submitted after deterministic checks",
            response.get("id", ""), response.get("status", ""), response,
        )
        return {
            "ok": True, "submitted": True, "mode": "ALPACA_PAPER",
            "signal_id": row["id"], "client_order_id": order_id,
            "broker_order_id": response.get("id"),
            "broker_status": response.get("status"),
        }
    finally:
        if own_store:
            store.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--signal-id", type=int)
    parser.add_argument("--latest", action="store_true")
    args = parser.parse_args()
    if not args.signal_id and not args.latest:
        parser.error("use --signal-id ID or --latest")
    result = execute_signal(args.signal_id)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
