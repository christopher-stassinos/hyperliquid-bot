from __future__ import annotations

import argparse
import time

from config import CONFIG, Config
from public_data import HyperliquidClient
from store import Store


def collect_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    # Build lazily so fully fixtured runs perform no network I/O.
    fixtures = fixtures or {}
    errors = snapshots = assets = 0
    for symbol in cfg.perp_watchlist:
        try:
            snapshot = fixtures.get(symbol)
            if snapshot is None:
                if client is None:
                    client = HyperliquidClient.from_config(cfg)
                snapshot = client.market_snapshot(symbol)
            store.market(snapshot)
            snapshots += 1
            assets += 1
        except Exception:
            errors += 1
    store.conn.commit()
    store.run(assets, snapshots, errors)
    return {"assets": assets, "snapshots": snapshots, "errors": errors}


def selftest() -> int:
    cfg = Config(perp_watchlist=("BTC", "ETH"), db_path=":memory:")
    store = Store(":memory:")
    fixtures = {
        "BTC": type("Snap", (), {
            "symbol": "BTC", "mark_price": 60000.0, "mid_price": 60000.5,
            "oracle_price": 59995.0, "prev_day_price": 59400.0,
            "daily_change": 0.0101, "funding": 0.0001, "premium": 0.0002,
            "open_interest": 2_000_000.0, "day_notional_volume": 1_200_000_000.0,
            "bid": 60000.0, "ask": 60001.0, "spread_pct": 0.0000167,
            "sz_decimals": 5, "max_leverage": 25,
        })(),
        "ETH": type("Snap", (), {
            "symbol": "ETH", "mark_price": 3000.0, "mid_price": 3000.5,
            "oracle_price": 2998.0, "prev_day_price": 2970.0,
            "daily_change": 0.0101, "funding": 0.0001, "premium": 0.0002,
            "open_interest": 1_500_000.0, "day_notional_volume": 600_000_000.0,
            "bid": 3000.0, "ask": 3000.5, "spread_pct": 0.000166,
            "sz_decimals": 4, "max_leverage": 20,
        })(),
    }
    result = collect_once(cfg, store, fixtures=fixtures)
    assert result == {"assets": 2, "snapshots": 2, "errors": 0}
    assert store.counts()["market_snapshots"] == 2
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
                f"collected {result['snapshots']} Hyperliquid perp snapshots across "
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
