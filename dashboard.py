from __future__ import annotations

import subprocess
import json
from pathlib import Path
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template

from config import CONFIG
from public_data import HyperliquidClient
from store import Store

app = Flask(__name__)


def gpu_state() -> dict:
    try:
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        name, total, used, util, temp = [x.strip() for x in output.split(",", 4)]
        return {
            "available": True,
            "name": name,
            "memory_total_mb": int(total),
            "memory_used_mb": int(used),
            "utilization": int(util),
            "temperature_c": int(temp),
        }
    except Exception:
        return {"available": False}


def paper_market_maker_state() -> dict:
    path = Path("artifacts/paper_mm_report.json")
    if not path.exists():
        return {"available": False}
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        return {"available": True, **report}
    except (OSError, ValueError):
        return {"available": False}


def state() -> dict:
    store = Store(CONFIG.db_path)
    try:
        client = (
            HyperliquidClient.from_config(CONFIG)
            if CONFIG.hyperliquid_account_address and CONFIG.strategy != "market_maker"
            else None
        )
        if client:
            store.sync_positions(client.sync_positions())
        positions = store.open_positions()
        margin_used = sum(float(x["margin_used"]) for x in positions)
        position_value = sum(float(x["position_value"]) for x in positions)
        unrealized_pnl = sum(float(x["unrealized_pnl"]) for x in positions)
        return {
            "mode": "HYPERLIQUID FUTURES",
            "configured": CONFIG.configured,
            "execution_enabled": CONFIG.execution_enabled,
            "positions": positions,
            "summary": {
                "open_positions": len(positions),
                "margin_used": margin_used,
                "position_value": position_value,
                "unrealized_pnl": unrealized_pnl,
            },
            "counts": store.counts(),
            "collection_runs": store.latest("collection_runs", 8),
            "markets": store.latest("market_snapshots", 14),
            "signals": store.latest("signals", 12),
            "executions": store.latest("execution_events", 10),
            "gpu_runs": store.latest("gpu_runs", 5),
            "training": store.training_readiness(),
            "gpu": gpu_state(),
            "paper_market_maker": paper_market_maker_state(),
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    finally:
        store.close()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def api_state():
    return jsonify(state())


if __name__ == "__main__":
    app.run(CONFIG.dashboard_host, CONFIG.dashboard_port, debug=False)
