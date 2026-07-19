from __future__ import annotations

import json

from config import CONFIG
from store import Store


def build_report() -> dict:
    store = Store(CONFIG.db_path)
    try:
        return {
            "mode": "HYPERLIQUID FUTURES",
            "execution_enabled": CONFIG.execution_enabled,
            "configured": CONFIG.configured,
            "counts": store.counts(),
            "latest_run": (store.latest("collection_runs", 1) or [None])[0],
            "latest_gpu": (store.latest("gpu_runs", 1) or [None])[0],
            "signals": store.latest("signals", 10),
            "positions": store.open_positions(),
            "executions": store.latest("execution_events", 10),
        }
    finally:
        store.close()


if __name__ == "__main__":
    print(json.dumps(build_report(), indent=2))
