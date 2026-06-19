import tempfile

from config import Config
from models import Signal
from openclaw_trade import execute_signal
from store import Store


class FakeClient:
    def account(self):
        return {"equity": "100000", "last_equity": "100000"}

    def clock(self):
        return {"is_open": True}

    def positions(self):
        return []

    def orders(self, status="open", limit=100):
        return []

    def submit_paper_order(self, symbol, qty, limit_price, client_order_id):
        return {
            "id": "paper-order-123", "status": "accepted", "symbol": symbol,
            "qty": str(qty), "limit_price": str(limit_price),
            "client_order_id": client_order_id,
        }


def main() -> int:
    path = tempfile.mktemp(suffix=".db")
    store = Store(path)
    signal = Signal(
        "SPY", "SPY260717C00610000", "BUY_CALL", 0.90, 100.0, 1,
        "test", "baseline",
    )
    store.signal(signal)
    cfg = Config(
        api_key="paper", secret_key="paper", paper_execution=True,
        db_path=path, min_signal_score=0.65,
    )
    result = execute_signal(1, cfg, store, FakeClient())
    assert result["submitted"] is True
    repeat = execute_signal(1, cfg, store, FakeClient())
    assert repeat["submitted"] is False
    assert store.counts()["execution_attempts"] == 1
    closed = Config(
        api_key="paper", secret_key="paper", paper_execution=False, db_path=path
    )
    blocked = execute_signal(None, closed, store, FakeClient())
    assert blocked["submitted"] is False
    print("OPENCLAW TRADE TEST PASSED: one idempotent Alpaca paper submission.")
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
