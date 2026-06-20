from __future__ import annotations

import subprocess
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template

from config import CONFIG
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
            text=True, timeout=5,
        ).strip()
        name, total, used, util, temp = [x.strip() for x in output.split(",", 4)]
        return {
            "available": True, "name": name, "memory_total_mb": int(total),
            "memory_used_mb": int(used), "utilization": int(util),
            "temperature_c": int(temp),
        }
    except Exception:
        return {"available": False}


def state() -> dict:
    store = Store(CONFIG.db_path)
    try:
        store.mark_paper_positions()
        positions = store.open_paper_positions()
        invested = sum(float(x["invested"]) for x in positions)
        value = sum(float(x["current_value"]) for x in positions)
        return {
            "mode": "LOCAL PAPER / PUBLIC DATA",
            "configured": True,
            "execution_enabled": CONFIG.paper_trading,
            "positions": positions,
            "summary": {
                "open_positions": len(positions),
                "invested": invested,
                "current_value": value,
                "unrealized_pnl": value - invested,
            },
            "counts": store.counts(),
            "collection_runs": store.latest("collection_runs", 8),
            "underlyings": store.latest("underlying_snapshots", 14),
            "signals": store.latest("signals", 12),
            "gpu_runs": store.latest("gpu_runs", 5),
            "training": store.training_readiness(),
            "gpu": gpu_state(),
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
