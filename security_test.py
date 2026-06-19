from alpaca_client import AlpacaClient
from config import Config


class NoNetwork:
    def post(self, *args, **kwargs):
        raise AssertionError("network post must not be reached")


def main() -> int:
    try:
        Config(trading_base="https://api.alpaca.markets").assert_paper_only()
        raise AssertionError("live endpoint was accepted")
    except RuntimeError:
        pass
    client = AlpacaClient(
        Config(api_key="demo", secret_key="demo", paper_execution=False),
        session=NoNetwork(),
    )
    try:
        client.submit_paper_order(
            "SPY260717C00610000", 1, 1.25, "security-test-order"
        )
        raise AssertionError("execution gate was bypassed")
    except RuntimeError:
        pass
    print("SECURITY TEST PASSED: live endpoint and closed execution gate rejected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
