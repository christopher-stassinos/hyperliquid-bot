from __future__ import annotations

import subprocess
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template

from alpaca_client import AlpacaClient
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
        account = None
        positions = []
        orders = []
        if CONFIG.configured:
            client = AlpacaClient(CONFIG)
            try:
                account = client.account()
                positions = client.positions()
                orders = client.orders(limit=20)
            except Exception as exc:
                account = {"error": str(exc)}
        return {
            "mode": "PAPER ONLY",
            "configured": CONFIG.configured,
            "execution_enabled": CONFIG.paper_execution,
            "account": account,
            "positions": positions,
            "orders": orders,
            "counts": store.counts(),
            "collection_runs": store.latest("collection_runs", 8),
            "underlyings": store.latest("underlying_snapshots", 10),
            "signals": store.latest("signals", 12),
            "execution_attempts": store.latest("execution_attempts", 12),
            "gpu_runs": store.latest("gpu_runs", 5),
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
