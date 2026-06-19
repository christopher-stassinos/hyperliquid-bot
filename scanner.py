from __future__ import annotations

import argparse

from alpaca_client import AlpacaClient
from collector import normalize_option
from config import CONFIG, Config
from models import OptionQuote
from risk import approve
from store import Store
from strategy import build_strategy


def scan_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    client = client or AlpacaClient(cfg)
    strategy = build_strategy(cfg)
    fixtures = fixtures or {}
    signals = []
    submitted = []
    positions = fixtures.get("positions")
    if positions is None:
        positions = client.positions() if cfg.configured else []
    day_pnl = float(fixtures.get("day_pnl", 0.0))
    for underlying in cfg.watchlist:
        try:
            data = fixtures.get(underlying)
            if data:
                price = data["price"]
                change = data["change"]
                rows = data["options"]
            else:
                stock = client.stock_snapshot(underlying)
                day = stock.get("dailyBar") or {}
                prev = stock.get("prevDailyBar") or {}
                price = float(day["c"])
                change = price / float(prev["c"]) - 1
                contracts = {
                    x["symbol"]: x for x in client.option_contracts(underlying)
                }
                snapshots = client.option_chain(underlying).get("snapshots", {})
                rows = [
                    normalize_option(contracts[symbol], snap, underlying)
                    for symbol, snap in snapshots.items() if symbol in contracts
                ]
            quotes = [OptionQuote(**{k: row[k] for k in OptionQuote.__dataclass_fields__}) for row in rows]
            signal = strategy.decide(underlying, price, change, quotes)
            if not signal:
                continue
            approved, reason = approve(cfg, signal, len(positions), day_pnl)
            signal.thesis += f" Risk: {reason}."
            store.signal(signal)
            signals.append(signal)
            if approved and cfg.paper_execution:
                order = client.submit_paper_order(
                    signal.option_symbol, signal.quantity, signal.premium / 100,
                    f"options-lab-scan-{signal.option_symbol}",
                )
                submitted.append(order)
        except Exception as exc:
            signals.append({"underlying": underlying, "error": str(exc)})
    return {"signals": signals, "submitted": submitted}


def selftest() -> int:
    cfg = Config(
        watchlist=("SPY",), db_path=":memory:", min_signal_score=0.40,
        paper_execution=False,
    )
    store = Store(":memory:")
    fixtures = {
        "positions": [], "day_pnl": 0,
        "SPY": {
            "price": 600, "change": 0.015,
            "options": [{
                "symbol": "SPY260717C00610000", "underlying": "SPY",
                "option_type": "call", "strike": 610, "expiration": "2026-07-17",
                "bid": 1.20, "ask": 1.30, "delta": 0.36, "gamma": 0.02,
                "theta": -0.08, "vega": 0.15, "iv": 0.22,
                "open_interest": 1500,
            }],
        },
    }
    result = scan_once(cfg, store, fixtures=fixtures)
    assert len(result["signals"]) == 1
    assert result["submitted"] == []
    assert store.counts()["signals"] == 1
    print("SCANNER SELFTEST PASSED: candidate created; no order submitted.")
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
            f"{len(result['submitted'])} Alpaca paper orders"
        )
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
