from __future__ import annotations

import argparse

from config import CONFIG, Config
from public_data import HyperliquidClient
from risk import approve
from store import Store
from strategy import build_strategy


class FixtureClient:
    def __init__(self, snapshots, positions=None, execution_response=None, execution_enabled=True):
        self.snapshots = snapshots
        self.positions = positions or []
        self.execution_response = execution_response or {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": {"oid": 12345}}]}},
        }
        self.execution_enabled = execution_enabled
        self.placed_orders = []
        self.leverage_updates = []

    def market_snapshot(self, symbol: str):
        return self.snapshots[symbol]

    def sync_positions(self):
        return self.positions

    def place_market_order(self, symbol: str, side: str, size: float, leverage: int):
        self.placed_orders.append(
            {"symbol": symbol, "side": side, "size": size, "leverage": leverage}
        )
        return self.execution_response


def scan_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    fixtures = fixtures or {}
    client = client or HyperliquidClient.from_config(cfg)
    strategy = build_strategy(cfg)
    positions = fixtures.get("positions") or client.sync_positions()
    store.sync_positions(positions)
    open_symbols = store.open_position_symbols()
    day_pnl = sum(float(x["unrealized_pnl"]) for x in store.open_positions())
    signals = []
    orders = []
    for symbol in cfg.perp_watchlist:
        try:
            snapshot = fixtures.get(symbol) or client.market_snapshot(symbol)
            signal = strategy.decide(snapshot)
            if not signal:
                continue
            approved, reason = approve(cfg, signal, len(open_symbols), day_pnl)
            if signal.symbol in open_symbols:
                approved, reason = False, "symbol already has an open position"
            signal.thesis += f" Risk: {reason}."
            store.signal(signal)
            signal_id = store.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            signals.append(signal)
            if approved and client.execution_enabled:
                response = client.place_market_order(
                    signal.symbol, signal.side, signal.size, signal.leverage
                )
                store.record_execution(signal_id, signal.symbol, signal.action, response)
                orders.append({
                    "signal_id": signal_id,
                    "symbol": signal.symbol,
                    "side": signal.side,
                    "size": signal.size,
                    "response": response,
                })
        except Exception as exc:
            signals.append({"symbol": symbol, "error": str(exc)})
    if hasattr(client, "sync_positions"):
        store.sync_positions(client.sync_positions())
    return {"signals": signals, "orders": orders}


def selftest() -> int:
    cfg = Config(
        perp_watchlist=("BTC",),
        db_path=":memory:",
        min_signal_score=0.40,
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
