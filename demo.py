"""Seed a clearly labeled offline Hyperliquid futures demo and run CUDA training."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from config import CONFIG, Config
from gpu_worker import train
from scanner import FixtureClient, scan_once
from store import Store


def _snap(symbol: str, mark: float, prev_day: float, funding: float, oi: float, volume: float, sz_decimals: int):
    bid = mark - (mark * 0.0002)
    ask = mark + (mark * 0.0002)
    return type("Snap", (), {
        "symbol": symbol,
        "mark_price": mark,
        "mid_price": (bid + ask) / 2,
        "oracle_price": mark,
        "prev_day_price": prev_day,
        "daily_change": mark / prev_day - 1,
        "funding": funding,
        "premium": 0.0002,
        "open_interest": oi,
        "day_notional_volume": volume,
        "bid": bid,
        "ask": ask,
        "spread_pct": (ask - bid) / mark,
        "sz_decimals": sz_decimals,
        "max_leverage": 20,
    })()


def seed(reset=False) -> dict:
    path = Path(CONFIG.db_path)
    if reset and path.exists():
        path.unlink()
    store = Store(CONFIG.db_path)
    try:
        for i in range(16):
            for symbol, base, phase, prev, oi, volume, decimals in (
                ("BTC", 60000.0, 0.0, 59400.0, 2_000_000.0, 1_300_000_000.0, 5),
                ("ETH", 3000.0, 0.8, 2970.0, 1_500_000.0, 700_000_000.0, 4),
                ("SOL", 150.0, 1.4, 147.0, 1_200_000.0, 550_000_000.0, 2),
            ):
                move = math.sin(i / 3 + phase) * 0.01
                mark = base * (1 + move + i * 0.0005)
                snapshot = _snap(symbol, mark, prev, 0.0001, oi, volume, decimals)
                store.market(snapshot)
        store.conn.commit()
        store.run(3, 48, 0)
        fixtures = {
            "BTC": _snap("BTC", 60600.0, 59400.0, 0.0001, 2_000_000.0, 1_300_000_000.0, 5),
            "ETH": _snap("ETH", 2940.0, 2970.0, -0.0001, 1_500_000.0, 700_000_000.0, 4),
        }
        cfg = Config(
            perp_watchlist=("BTC", "ETH"),
            db_path=CONFIG.db_path,
            strategy="baseline",
            min_signal_score=0.40,
            hyperliquid_live_trading=True,
            hyperliquid_account_address="0xabc",
            hyperliquid_secret_key="0x123",
        )
        client = FixtureClient(fixtures, positions=[])
        result = scan_once(cfg, store, client=client)
        store.conn.execute("UPDATE signals SET thesis='OFFLINE DEMO | ' || thesis")
        store.conn.commit()
        trained = train(store.training_rows(), CONFIG.model_path, epochs=40)
        store.gpu_run(**trained)
        return {
            "signals": len(result["signals"]),
            "orders": len(result["orders"]),
            "gpu": trained,
            "counts": store.counts(),
        }
    finally:
        store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    print(seed(args.reset))
