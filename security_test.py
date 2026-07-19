from pathlib import Path

from config import Config
from public_data import HyperliquidClient


class FakeInfo:
    def __init__(self):
        self.meta_calls = 0

    def meta(self):
        self.meta_calls += 1
        return {"universe": [{"name": "BTC", "szDecimals": 5, "maxLeverage": 40}]}

    def meta_and_asset_ctxs(self):
        return [
            {"universe": [{"name": "BTC", "szDecimals": 5, "maxLeverage": 40}]},
            [{
                "funding": "0.0001",
                "openInterest": "2000000",
                "prevDayPx": "59400",
                "dayNtlVlm": "1000000000",
                "premium": "0.0002",
                "oraclePx": "59995",
                "markPx": "60000",
                "midPx": "60000.5",
            }],
        ]

    def l2_snapshot(self, name: str):
        assert name == "BTC"
        return {
            "coin": "BTC",
            "levels": [
                [{"px": "60000", "sz": "1.0", "n": 1}],
                [{"px": "60001", "sz": "1.0", "n": 1}],
            ],
        }


def main() -> int:
    client = HyperliquidClient(Config(), info=FakeInfo())
    snapshot = client.market_snapshot("BTC")
    assert snapshot.symbol == "BTC"
    assert snapshot.mark_price == 60000.0
    forbidden = (
        "alpaca.markets",
        "api.alpaca",
        "paper_positions",
        "option_chain(",
        "Cboe",
        "Kraken public ticker",
    )
    source_files = [
        p for p in Path(".").glob("*.py")
        if p.name != Path(__file__).name
    ]
    text = "\n".join(p.read_text(encoding="utf-8") for p in source_files)
    for value in forbidden:
        assert value not in text, f"forbidden legacy surface still present: {value}"
    print("SECURITY TEST PASSED: Hyperliquid adapter active; legacy Alpaca/options surface removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
