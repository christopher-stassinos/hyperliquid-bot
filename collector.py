from __future__ import annotations

import argparse
import time

from alpaca_client import AlpacaClient
from config import CONFIG, Config
from store import Store


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_option(contract: dict, snapshot: dict, underlying: str) -> dict:
    quote = snapshot.get("latestQuote") or snapshot.get("latest_quote") or {}
    greeks = snapshot.get("greeks") or {}
    option_type = str(
        contract.get("type") or contract.get("option_type") or ""
    ).lower()
    return {
        "underlying": underlying,
        "symbol": contract.get("symbol") or snapshot.get("symbol") or "",
        "option_type": option_type,
        "strike": _float(contract.get("strike_price")),
        "expiration": str(contract.get("expiration_date") or ""),
        "bid": _float(quote.get("bp") or quote.get("bid_price")),
        "ask": _float(quote.get("ap") or quote.get("ask_price")),
        "delta": _float(greeks.get("delta")),
        "gamma": _float(greeks.get("gamma")),
        "theta": _float(greeks.get("theta")),
        "vega": _float(greeks.get("vega")),
        "iv": _float(
            snapshot.get("impliedVolatility")
            or snapshot.get("implied_volatility")
        ),
        "open_interest": int(_float(
            snapshot.get("openInterest") or snapshot.get("open_interest")
        )),
        "raw": snapshot,
    }


def collect_once(cfg: Config, store: Store, client=None, fixtures=None) -> dict:
    client = client or AlpacaClient(cfg)
    fixtures = fixtures or {}
    errors = contracts_count = underlyings = 0
    for symbol in cfg.watchlist:
        try:
            stock = fixtures.get(symbol, {}).get("stock") or client.stock_snapshot(symbol)
            daily = stock.get("dailyBar") or stock.get("daily_bar") or {}
            previous = stock.get("prevDailyBar") or stock.get("prev_daily_bar") or {}
            price = _float(daily.get("c") or daily.get("close"))
            prev = _float(previous.get("c") or previous.get("close"))
            change = (price / prev - 1) if prev else 0.0
            store.underlying(
                symbol, price, change, _float(daily.get("v") or daily.get("volume"))
            )
            contracts = (
                fixtures.get(symbol, {}).get("contracts")
                or client.option_contracts(symbol)
            )
            chain_payload = (
                fixtures.get(symbol, {}).get("chain") or client.option_chain(symbol)
            )
            snapshots = chain_payload.get("snapshots") or chain_payload
            contract_map = {x.get("symbol"): x for x in contracts}
            for option_symbol, snapshot in snapshots.items():
                contract = contract_map.get(option_symbol)
                if not contract:
                    continue
                row = normalize_option(contract, snapshot, symbol)
                if row["symbol"] and row["ask"] > 0:
                    store.option(row)
                    contracts_count += 1
            underlyings += 1
        except Exception:
            errors += 1
    store.conn.commit()
    store.run(underlyings, contracts_count, errors)
    return {
        "underlyings": underlyings, "contracts": contracts_count, "errors": errors
    }


def selftest() -> int:
    cfg = Config(watchlist=("SPY",), db_path=":memory:")
    store = Store(":memory:")
    fixtures = {
        "SPY": {
            "stock": {
                "dailyBar": {"c": 600, "v": 1_000_000},
                "prevDailyBar": {"c": 594},
            },
            "contracts": [{
                "symbol": "SPY260717C00610000", "type": "call",
                "strike_price": "610", "expiration_date": "2026-07-17",
            }],
            "chain": {"snapshots": {
                "SPY260717C00610000": {
                    "latestQuote": {"bp": 3.0, "ap": 3.2},
                    "greeks": {
                        "delta": 0.36, "gamma": 0.02, "theta": -0.08, "vega": 0.15,
                    },
                    "impliedVolatility": 0.22, "openInterest": 1200,
                }
            }},
        }
    }
    result = collect_once(cfg, store, fixtures=fixtures)
    assert result == {"underlyings": 1, "contracts": 1, "errors": 0}
    assert store.counts()["option_snapshots"] == 1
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
    if not CONFIG.configured:
        print(
            "Alpaca paper credentials are not configured. "
            "Run demo.py --reset for the offline portfolio preview."
        )
        return 2
    store = Store(CONFIG.db_path)
    try:
        while True:
            result = collect_once(CONFIG, store)
            print(
                f"collected {result['contracts']} option snapshots across "
                f"{result['underlyings']} underlyings; {result['errors']} errors",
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
