"""Hermetic paper-test harness for the inventory-aware market maker.

No network client is imported or constructed. Results are simulations, not live
fills and not evidence of future profitability.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
from dataclasses import replace
from pathlib import Path

from config import CONFIG, Config
from market_maker import PaperMarketMaker
from models import MarketSnapshot


def snapshot(mark: float, previous: float, spread_bps: float = 1.2) -> MarketSnapshot:
    half = mark * spread_bps / 20_000
    bid, ask = mark - half, mark + half
    return MarketSnapshot(
        symbol="BTC", mark_price=mark, mid_price=mark, oracle_price=mark,
        prev_day_price=previous, daily_change=mark / previous - 1,
        funding=0.00001, premium=0.0, open_interest=2_000_000,
        day_notional_volume=1_000_000_000, bid=bid, ask=ask,
        spread_pct=(ask - bid) / mark, sz_decimals=5, max_leverage=25,
    )


def synthetic_series(steps: int, seed: int, regime: str) -> list[MarketSnapshot]:
    rng = random.Random(seed)
    mark = 118_234.5
    previous = mark
    series = []
    for i in range(steps):
        noise = rng.gauss(0, 0.00065)
        if regime == "range":
            drift = -0.06 * math.log(mark / 118_234.5)
        elif regime == "trend_up":
            drift = 0.00012
        elif regime == "trend_down":
            drift = -0.00012
        elif regime == "shock":
            drift = -0.025 if i == steps // 2 else 0.0
        else:
            raise ValueError(f"unknown regime: {regime}")
        mark *= math.exp(drift + noise)
        series.append(snapshot(mark, previous))
    return series


def database_series(path: str, limit: int) -> list[MarketSnapshot]:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT * FROM market_snapshots WHERE symbol='BTC' ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()[::-1]
    finally:
        conn.close()
    return [
        MarketSnapshot(**{key: row[key] for key in MarketSnapshot.__dataclass_fields__})
        for row in rows
    ]


def run_scenarios(cfg: Config, steps: int, seed: int) -> dict:
    scenarios = {}
    for offset, regime in enumerate(("range", "trend_up", "trend_down", "shock")):
        engine = PaperMarketMaker(cfg, initial_cash=10_000)
        report = engine.run(synthetic_series(steps, seed + offset, regime))
        report["net_pnl"] = round(report["equity"] - 10_000, 8)
        scenarios[regime] = report
    return {
        "mode": "PAPER",
        "warning": "Simulated fills only; no venue orders and no profit guarantee.",
        "seed": seed,
        "steps_per_scenario": steps,
        "scenarios": scenarios,
        "aggregate_net_pnl": round(sum(x["net_pnl"] for x in scenarios.values()), 8),
        "worst_drawdown": max(x["max_drawdown"] for x in scenarios.values()),
        "total_fills": sum(x["fills"] for x in scenarios.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline Hyperliquid market-maker paper test")
    parser.add_argument("--steps", type=int, default=5_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--db", help="Replay BTC snapshots from a local SQLite database")
    parser.add_argument("--output", default="artifacts/paper_mm_report.json")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.steps < 2:
        raise SystemExit("--steps must be >= 2")

    cfg = replace(
        CONFIG,
        strategy="market_maker",
        paper_trading=True,
        hyperliquid_live_trading=False,
        hyperliquid_use_testnet=True,
    )
    if args.db:
        series = database_series(args.db, args.steps)
        if len(series) < 2:
            raise SystemExit("database needs at least two BTC snapshots")
        engine = PaperMarketMaker(cfg, initial_cash=10_000)
        mm_report = engine.run(series)
        mm_report["net_pnl"] = round(mm_report["equity"] - 10_000, 8)
        report = {
            "mode": "PAPER", "source": "LOCAL_SQLITE", "scenarios": {"replay": mm_report},
            "warning": "Historical-book simulation only; no venue orders and no profit guarantee.",
        }
    else:
        report = run_scenarios(cfg, 250 if args.selftest else args.steps, args.seed)

    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.selftest:
        assert report["mode"] == "PAPER"
        assert report["total_fills"] > 0
        print("PAPER MARKET MAKER SELFTEST PASSED: simulated fills only; no network or orders.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
