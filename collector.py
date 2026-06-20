from __future__ import annotations

import argparse
import time

from config import CONFIG, Config
from public_data import PublicDataClient
from store import Store


def collect_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    client = client or PublicDataClient(cfg)
    fixtures = fixtures or {}
    errors = contracts_count = assets = 0
    for symbol in cfg.stock_watchlist:
        try:
            data = fixtures.get(symbol)
            stock = data["snapshot"] if data else client.stock_snapshot(symbol)
            store.underlying(
                symbol, stock["price"], stock["change"], stock["volume"]
            )
            options = data["options"] if data else client.option_chain(symbol)
            for row in options:
                if row["symbol"] and row["ask"] > 0:
                    store.option(row)
                    contracts_count += 1
            assets += 1
        except Exception:
            errors += 1
    for symbol in cfg.crypto_watchlist:
        try:
            data = fixtures.get(symbol)
            crypto = data["snapshot"] if data else client.crypto_snapshot(symbol)
            store.underlying(
                symbol, crypto["price"], crypto["change"], crypto["volume"]
            )
            assets += 1
        except Exception:
            errors += 1
    store.conn.commit()
    store.run(assets, contracts_count, errors)
    return {"assets": assets, "contracts": contracts_count, "errors": errors}


def selftest() -> int:
    cfg = Config(
        stock_watchlist=("SPY",), crypto_watchlist=("BTC/USD",), db_path=":memory:"
    )
    store = Store(":memory:")
    option = {
        "symbol": "SPY260717C00610000", "underlying": "SPY",
        "option_type": "call", "strike": 610, "expiration": "2026-07-17",
        "bid": 1.20, "ask": 1.30, "delta": 0.36, "gamma": 0.0,
        "theta": 0.0, "vega": 0.0, "iv": 0.22,
        "open_interest": 1200, "raw": {"source": "fixture"},
    }
    fixtures = {
        "SPY": {"snapshot": {
            "price": 600, "change": 0.01, "volume": 1_000_000,
        }, "options": [option]},
        "BTC/USD": {"snapshot": {
            "price": 100_000, "change": 0.02, "volume": 1200,
        }},
    }
    result = collect_once(cfg, store, fixtures=fixtures)
    assert result == {"assets": 2, "contracts": 1, "errors": 0}
    assert store.counts()["option_snapshots"] == 1
    assert store.counts()["underlying_snapshots"] == 2
    print("COLLECTOR SELFTEST PASSED:", result)
    store.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    store = Store(CONFIG.db_path)
    try:
        while True:
            result = collect_once(CONFIG, store)
            print(
                f"collected {result['contracts']} public option quotes across "
                f"{result['assets']} assets; {result['errors']} errors",
                flush=True,
            )
            if args.once:
                break
            time.sleep(CONFIG.collect_seconds)
    except KeyboardInterrupt:
        print("collector stopped")
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
