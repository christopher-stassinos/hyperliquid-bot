"""Seed a clearly labeled offline portfolio demo and run CUDA training."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from config import CONFIG, Config
from gpu_worker import train
from scanner import scan_once
from store import Store


def seed(reset=False) -> dict:
    path = Path(CONFIG.db_path)
    if reset and path.exists():
        path.unlink()
    store = Store(CONFIG.db_path)
    try:
        for i in range(16):
            for symbol, base, phase in (
                ("SPY", 602.0, 0.0), ("QQQ", 535.0, 0.8), ("IWM", 214.0, 1.4),
            ):
                move = math.sin(i / 3 + phase) * 0.008
                price = base * (1 + move + i * 0.0005)
                store.underlying(symbol, price, move, 8_000_000 + i * 180_000)
        store.run(3, 18, 0)
        fixtures = {
            "positions": [], "day_pnl": 0,
            "SPY": {
                "price": 606.2, "change": 0.012,
                "options": [{
                    "symbol": "SPY260717C00610000", "underlying": "SPY",
                    "option_type": "call", "strike": 610, "expiration": "2026-07-17",
                    "bid": 1.18, "ask": 1.28, "delta": 0.36, "gamma": 0.02,
                    "theta": -0.08, "vega": 0.15, "iv": 0.225,
                    "open_interest": 4200,
                }],
            },
            "QQQ": {
                "price": 531.4, "change": -0.011,
                "options": [{
                    "symbol": "QQQ260717P00525000", "underlying": "QQQ",
                    "option_type": "put", "strike": 525, "expiration": "2026-07-17",
                    "bid": 1.02, "ask": 1.12, "delta": -0.34, "gamma": 0.018,
                    "theta": -0.07, "vega": 0.14, "iv": 0.238,
                    "open_interest": 3100,
                }],
            },
        }
        cfg = Config(
            stock_watchlist=("SPY", "QQQ"), crypto_watchlist=(),
            db_path=CONFIG.db_path, min_signal_score=0.40, paper_trading=True,
        )
        for underlying in ("SPY", "QQQ"):
            for row in fixtures[underlying]["options"]:
                store.option({**row, "raw": {"source": "OFFLINE DEMO"}})
        store.conn.commit()
        result = scan_once(cfg, store, fixtures=fixtures)
        store.conn.execute(
            "UPDATE signals SET thesis='OFFLINE DEMO | ' || thesis"
        )
        store.conn.commit()
        trained = train(store.training_rows(), CONFIG.model_path, epochs=40)
        store.gpu_run(**trained)
        return {
            "signals": len(result["signals"]), "gpu": trained,
            "counts": store.counts(),
        }
    finally:
        store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    print(seed(args.reset))
