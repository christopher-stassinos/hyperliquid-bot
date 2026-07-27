from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from config import CONFIG, Config
from precision import round_stop_price
from public_data import HyperliquidClient, response_status
from risk import approve
from store import Store
from strategy import build_strategy


class FixtureClient:
    def __init__(self, snapshots, positions=None, fills=None, execution_response=None, execution_enabled=True):
        self.snapshots = snapshots
        self.positions = positions or []
        self.fills = fills or []
        self.execution_response = execution_response or {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": {"oid": 12345}}]}},
        }
        self.execution_enabled = execution_enabled
        self.placed_orders = []
        self.leverage_updates = []
        self.stop_orders = []
        self.closed_positions = []

    def market_snapshot(self, symbol: str):
        return self.snapshots[symbol]

    def sync_positions(self):
        return self.positions

    def user_fills(self):
        return self.fills

    def place_market_order(self, symbol: str, side: str, size: float, leverage: int):
        self.placed_orders.append(
            {"symbol": symbol, "side": side, "size": size, "leverage": leverage}
        )
        return self.execution_response

    def place_stop_order(self, symbol, position_side, size, trigger_price):
        self.stop_orders.append((symbol, position_side, size, trigger_price))
        return {"status": "ok", "response": {"data": {"statuses": [{"resting": {"oid": 987}}]}}}

    def close_position(self, symbol, size=None):
        self.closed_positions.append((symbol, size))
        return {"status": "ok", "response": {"data": {"statuses": [{"filled": {"oid": 654}}]}}}


def _engage_halt(cfg: Config, reason: str) -> None:
    """Create the HALT file so no further orders submit until reviewed."""
    try:
        Path(cfg.halt_file).write_text(
            f"{datetime.now(timezone.utc).isoformat()} {reason}\n", encoding="utf-8"
        )
    except OSError:
        pass


def scan_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    fixtures = fixtures or {}
    client = client or HyperliquidClient.from_config(cfg)
    strategy = build_strategy(cfg)
    positions = fixtures.get("positions") or client.sync_positions()
    store.sync_positions(positions)
    if hasattr(client, "user_fills"):
        store.sync_fills(client.user_fills())
    open_symbols = store.open_position_symbols()
    open_positions = store.open_positions()
    day_pnl = store.daily_realized_pnl() + sum(float(x["unrealized_pnl"]) for x in open_positions)
    total_notional = sum(abs(float(x["position_value"])) for x in open_positions)
    signals = []
    orders = []
    for symbol in cfg.perp_watchlist:
        try:
            snapshot = fixtures.get(symbol) or client.market_snapshot(symbol)
            signal = strategy.decide(snapshot)
            if not signal:
                continue
            approved, reason = approve(cfg, signal, len(open_symbols), day_pnl, total_notional)
            if signal.symbol in open_symbols:
                approved, reason = False, "symbol already has an open position"
            signal.thesis += f" Risk: {reason}."
            store.signal(signal)
            signal_id = store.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            signals.append(signal)
            if approved and len(orders) >= cfg.max_orders_per_scan:
                approved, reason = False, "per-scan order cap reached"
            if approved and Path(cfg.halt_file).exists():
                approved, reason = False, "HALT file present"
            if approved and client.execution_enabled:
                response = client.place_market_order(
                    signal.symbol, signal.side, signal.size, signal.leverage
                )
                accepted = store.record_execution(signal_id, signal.symbol, signal.action, response)
                if not accepted:
                    continue
                orders.append({
                    "signal_id": signal_id,
                    "symbol": signal.symbol,
                    "side": signal.side,
                    "size": signal.size,
                    "response": response,
                })
                open_symbols.add(signal.symbol)
                total_notional += signal.reference_price * signal.size
                raw_stop = signal.reference_price * (
                    1 - cfg.stop_loss_pct if signal.side == "LONG" else 1 + cfg.stop_loss_pct
                )
                stop_price = round_stop_price(
                    raw_stop, snapshot.sz_decimals, signal.side, signal.reference_price
                )
                stop_response = client.place_stop_order(
                    signal.symbol, signal.side, signal.size, stop_price
                )
                stop_ok, stop_reason, _ = response_status(stop_response)
                if not stop_ok:
                    close_response = client.close_position(signal.symbol, signal.size)
                    close_ok, close_reason, _ = response_status(close_response)
                    if not close_ok:
                        raise RuntimeError(
                            f"protective stop rejected ({stop_reason}); emergency close rejected ({close_reason})"
                        )
                    open_symbols.discard(signal.symbol)
                    total_notional -= signal.reference_price * signal.size
                    _engage_halt(cfg, f"protective stop rejected: {stop_reason}")
                    raise RuntimeError(
                        f"protective stop rejected ({stop_reason}); emergency close filled; "
                        "HALT engaged"
                    )
        except Exception as exc:
            signals.append({"symbol": symbol, "error": str(exc)})
    if hasattr(client, "sync_positions"):
        store.sync_positions(client.sync_positions())
    return {"signals": signals, "orders": orders}


def selftest() -> int:
    cfg = Config(
        perp_watchlist=("BTC",),
        db_path=":memory:",
        strategy="baseline",
        min_signal_score=0.40,
        max_open_positions=2,
        hyperliquid_live_trading=True,
        hyperliquid_account_address="0xabc",
        hyperliquid_secret_key="0x123",
    )
    store = Store(":memory:")
    snapshot = type("Snap", (), {
        "symbol": "BTC", "mark_price": 60000.0, "mid_price": 60000.5,
        "oracle_price": 59995.0, "prev_day_price": 59400.0,
        "daily_change": 0.0101, "funding": 0.0001, "premium": 0.0002,
        "open_interest": 2_000_000.0, "day_notional_volume": 1_200_000_000.0,
        "bid": 60000.0, "ask": 60001.0, "spread_pct": 0.0000167,
        "sz_decimals": 5, "max_leverage": 25,
    })()
    positions = [
        {
            "symbol": "ETH",
            "side": "LONG",
            "size": 0.1,
            "entry_price": 3000.0,
            "mark_price": 3010.0,
            "position_value": 301.0,
            "margin_used": 100.0,
            "unrealized_pnl": 10.0,
            "leverage_type": "cross",
            "leverage_value": 3.0,
            "status": "OPEN",
        }
    ]
    from models import PositionSnapshot
    fixture_positions = [PositionSnapshot(**positions[0])]
    client = FixtureClient({"BTC": snapshot}, positions=fixture_positions)
    result = scan_once(cfg, store, client=client)
    assert len(result["signals"]) == 1
    assert len(result["orders"]) == 1
    assert store.counts()["signals"] == 1
    assert store.counts()["execution_events"] == 1
    print("SCANNER SELFTEST PASSED: Hyperliquid order path exercised with fixtures.")
    store.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    store = Store(CONFIG.db_path)
    try:
        result = scan_once(CONFIG, store)
        print(
            f"{len(result['signals'])} candidates; "
            f"{len(result['orders'])} Hyperliquid orders submitted"
        )
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
