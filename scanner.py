from __future__ import annotations

import argparse

from config import CONFIG, Config
from models import OptionQuote
from public_data import PublicDataClient
from risk import approve
from store import Store
from strategy import build_strategy


def scan_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    client = client or PublicDataClient(cfg)
    strategy = build_strategy(cfg)
    fixtures = fixtures or {}
    signals = []
    fills = []
    store.mark_paper_positions()
    positions = store.open_paper_positions()
    open_symbols = store.open_option_symbols()
    day_pnl = sum(float(x["unrealized_pnl"]) for x in positions)
    for underlying in cfg.stock_watchlist:
        try:
            data = fixtures.get(underlying)
            if data:
                price, change, rows = data["price"], data["change"], data["options"]
            else:
                stock = client.stock_snapshot(underlying)
                price, change = stock["price"], stock["change"]
                rows = client.option_chain(underlying)
            quotes = [
                OptionQuote(**{
                    k: row[k] for k in OptionQuote.__dataclass_fields__
                }) for row in rows
            ]
            signal = strategy.decide(underlying, price, change, quotes)
            if not signal:
                continue
            approved, reason = approve(cfg, signal, len(positions), day_pnl)
            if signal.option_symbol in open_symbols:
                approved, reason = False, "option already held in local paper ledger"
            signal.thesis += f" Risk: {reason}."
            store.signal(signal)
            signal_id = store.conn.execute(
                "SELECT last_insert_rowid()"
            ).fetchone()[0]
            signals.append(signal)
            if approved and cfg.paper_trading:
                ask = signal.premium / 100
                fill_price = ask * (1 + cfg.slippage_pct)
                store.paper_fill(signal_id, signal, fill_price)
                fills.append({
                    "signal_id": signal_id,
                    "symbol": signal.option_symbol,
                    "fill_price": fill_price,
                    "invested": fill_price * 100 * signal.quantity,
                })
                positions = store.open_paper_positions()
                open_symbols.add(signal.option_symbol)
        except Exception as exc:
            signals.append({"underlying": underlying, "error": str(exc)})
    return {"signals": signals, "paper_fills": fills}


def selftest() -> int:
    cfg = Config(
        stock_watchlist=("SPY",), crypto_watchlist=(), db_path=":memory:",
        min_signal_score=0.40, paper_trading=True,
    )
    store = Store(":memory:")
    fixtures = {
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
    assert len(result["paper_fills"]) == 1
    assert store.counts()["signals"] == 1
    assert store.counts()["paper_positions"] == 1
    print("SCANNER SELFTEST PASSED: local paper position opened; no broker exists.")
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
            f"{len(result['paper_fills'])} local simulated fills"
        )
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
