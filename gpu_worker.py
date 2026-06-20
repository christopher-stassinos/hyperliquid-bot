"""Optional CUDA training worker for next-snapshot direction research."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from config import CONFIG
from store import Store


def features(rows):
    return [
        [
            float(row["daily_change"]),
            math.log1p(max(float(row["volume"]), 0)) / 20,
            math.log1p(max(float(row["price"]), 0)) / 10,
        ]
        for row in rows
    ]


def train(rows, model_path: str, epochs=100, torch_module=None) -> dict:
    if len(rows) < 8:
        raise RuntimeError("Need at least 8 labeled snapshots before GPU training")
    torch = torch_module
    if torch is None:
        import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    x = torch.tensor(features(rows), dtype=torch.float32, device=device)
    y = torch.tensor(
        [[float(row["target"])] for row in rows],
        dtype=torch.float32, device=device,
    )
    model = torch.nn.Sequential(
        torch.nn.Linear(3, 32), torch.nn.ReLU(),
        torch.nn.Linear(32, 16), torch.nn.ReLU(),
        torch.nn.Linear(16, 1),
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
    loss_fn = torch.nn.BCEWithLogitsLoss()
    loss = None
    for _ in range(epochs):
        optimizer.zero_grad()
        loss = loss_fn(model(x), y)
        loss.backward()
        optimizer.step()
    path = Path(model_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "state_dict": model.state_dict(),
        "features": ["daily_change", "log_volume", "log_price"],
        "rows": len(rows), "device": device,
    }, path)
    return {
        "device": device, "rows": len(rows), "epochs": epochs,
        "loss": float(loss.detach().cpu()), "artifact": str(path),
    }


def synthetic_rows():
    return [
        {
            "price": 500 + i, "daily_change": ((i % 5) - 2) / 100,
            "volume": 1_000_000 + i * 10_000,
            "target": float(((i % 5) - 2) >= 0),
        }
        for i in range(40)
    ]


def selftest() -> int:
    try:
        result = train(synthetic_rows(), "artifacts/selftest_model.pt", epochs=5)
        assert result["rows"] == 40
        print("GPU SELFTEST PASSED:", json.dumps(result))
    except ImportError:
        print("GPU SELFTEST SKIPPED: install requirements-gpu.txt")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--readiness", action="store_true")
    parser.add_argument("--epochs", type=int, default=100)
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    store = Store(CONFIG.db_path)
    try:
        readiness = store.training_readiness()
        if args.readiness:
            print(json.dumps(readiness, indent=2))
            return 0 if readiness["ready"] else 2
        if not readiness["ready"]:
            raise RuntimeError(
                f"GPU training not ready: {readiness['labeled_rows']} labeled "
                f"rows; collect at least {readiness['minimum_labeled_rows']} "
                "time-separated rows first. Run gpu_worker.py --readiness."
            )
        result = train(store.training_rows(), CONFIG.model_path, args.epochs)
        store.gpu_run(**result)
        print(json.dumps(result, indent=2))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

