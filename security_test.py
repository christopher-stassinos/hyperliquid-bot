from pathlib import Path

from config import Config
from public_data import PublicDataClient


class GetOnlySession:
    def get(self, *args, **kwargs):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "chart": {"result": [{
                        "indicators": {"quote": [{
                            "close": [100.0, 101.0], "volume": [10, 11]
                        }]}
                    }]}
                }
        return Response()

    def post(self, *args, **kwargs):
        raise AssertionError("public-data client must never POST")


def main() -> int:
    client = PublicDataClient(Config(), session=GetOnlySession())
    assert client.stock_snapshot("TEST")["price"] == 101.0
    forbidden = (
        "paper-api.alpaca.markets", "api.alpaca.markets/v2/orders",
        "submit_paper_order", "client_order_id",
    )
    source_files = [
        p for p in Path(".").glob("*.py")
        if p.name != Path(__file__).name
    ]
    text = "\n".join(p.read_text(encoding="utf-8") for p in source_files)
    for value in forbidden:
        assert value not in text, f"forbidden broker execution surface: {value}"
    print("SECURITY TEST PASSED: GET-only data client; no broker order surface.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
