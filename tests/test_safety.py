from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from config import Config
from models import MarketSnapshot, PositionSnapshot
from public_data import HyperliquidClient, response_status
from scanner import FixtureClient, scan_once
from store import Store
from strategy import BaselineStrategy, LocalLLMResearchStrategy


def snap(symbol="BTC", mark=100.0):
    return MarketSnapshot(
        symbol=symbol, mark_price=mark, mid_price=mark, oracle_price=mark,
        prev_day_price=mark / 1.01, daily_change=0.01, funding=0.0001,
        premium=0.0, open_interest=2_000_000, day_notional_volume=1_000_000_000,
        bid=mark - 0.01, ask=mark + 0.01, spread_pct=0.0002,
        sz_decimals=3, max_leverage=25,
    )


def cfg(**kwargs):
    base = Config(
        perp_watchlist=("BTC", "ETH", "SOL"), db_path=":memory:",
        strategy="baseline",
        min_signal_score=0.1, max_open_positions=1,
        hyperliquid_live_trading=True, hyperliquid_account_address="0xabc",
        hyperliquid_secret_key="0x123", max_total_notional_usd=1500,
    )
    return replace(base, **kwargs)


def test_realized_daily_loss_blocks_new_orders():
    store = Store(":memory:")
    client = FixtureClient({"BTC": snap()}, fills=[
        {"tid": 1, "coin": "BTC", "time": int(datetime.now(timezone.utc).timestamp() * 1000),
         "closedPnl": "-160", "px": "100", "sz": "1", "side": "A"}
    ])
    result = scan_once(cfg(perp_watchlist=("BTC",), max_daily_loss=150), store, client)
    assert result["orders"] == []
    assert store.daily_realized_pnl() == -160


def test_position_cap_updates_after_each_accepted_order():
    snapshots = {s: snap(s) for s in ("BTC", "ETH", "SOL")}
    client = FixtureClient(snapshots)
    result = scan_once(cfg(), Store(":memory:"), client)
    assert len(result["orders"]) == 1
    assert len(client.placed_orders) == 1


def test_http_200_venue_rejection_is_not_an_order():
    rejected = {"status": "ok", "response": {"data": {"statuses": [{"error": "Insufficient margin"}]}}}
    client = FixtureClient({"BTC": snap()}, execution_response=rejected)
    store = Store(":memory:")
    result = scan_once(cfg(perp_watchlist=("BTC",)), store, client)
    assert result["orders"] == []
    assert store.latest("execution_events", 1)[0]["status"] == "REJECTED"


def test_halt_file_blocks_submission(tmp_path):
    halt = tmp_path / "HALT"
    halt.touch()
    client = FixtureClient({"BTC": snap()})
    result = scan_once(cfg(perp_watchlist=("BTC",), halt_file=str(halt)), Store(":memory:"), client)
    assert result["orders"] == []


def test_missing_book_data_is_rejected_not_scored_as_perfect():
    broken = snap()
    broken.bid = broken.ask = broken.mid_price = broken.spread_pct = 0.0
    assert BaselineStrategy(cfg()).decide(broken) is None


def test_llm_cannot_raise_deterministic_score(monkeypatch):
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": '{"confidence":1,"note":"buy"}'}}
    monkeypatch.setattr("strategy.requests.post", lambda *a, **k: Response())
    base = BaselineStrategy(cfg()).decide(snap())
    llm = LocalLLMResearchStrategy(cfg()).decide(snap())
    assert llm.score <= base.score


def test_leverage_rejection_prevents_market_open():
    class Exchange:
        def __init__(self): self.opened = False
        def update_leverage(self, *args, **kwargs):
            return {"status": "err", "response": "bad leverage"}
        def market_open(self, *args, **kwargs): self.opened = True
    exchange = Exchange()
    client = HyperliquidClient.__new__(HyperliquidClient)
    client.cfg = cfg()
    client.exchange = exchange
    client._meta_lookup = {"BTC": {"maxLeverage": 25}}
    with pytest.raises(RuntimeError, match="leverage"):
        client.place_market_order("BTC", "LONG", 1, 3)
    assert not exchange.opened


def test_stop_rejection_triggers_emergency_close(tmp_path):
    class RejectStopClient(FixtureClient):
        def place_stop_order(self, *args):
            return {"status": "ok", "response": {"data": {"statuses": [{"error": "bad trigger"}]}}}
    client = RejectStopClient({"BTC": snap()})
    scan_once(cfg(perp_watchlist=("BTC",), halt_file=str(tmp_path / "HALT")), Store(":memory:"), client)
    assert client.closed_positions == [("BTC", 1.5)]


def test_success_response_parser_distinguishes_fill_and_rejection():
    assert response_status({"status":"ok", "response":{"data":{"statuses":[{"filled":{"oid":1}}]}}})[0]
    assert not response_status({"status":"ok", "response":{"data":{"statuses":[{"error":"no"}]}}})[0]


def test_protective_stop_is_reduce_only():
    class Exchange:
        def __init__(self): self.kwargs = None
        def order(self, *args, **kwargs): self.kwargs = kwargs; return {"status":"ok", "response":{"data":{"statuses":[{"resting":{"oid":9}}]}}}
    exchange = Exchange()
    client = HyperliquidClient.__new__(HyperliquidClient)
    client.cfg = cfg()
    client.exchange = exchange
    client._meta_lookup = {"BTC": {"maxLeverage": 25}}
    client.place_stop_order("BTC", "LONG", 1.0, 98.0)
    assert exchange.kwargs["reduce_only"] is True
    assert exchange.kwargs["order_type"]["trigger"]["tpsl"] == "sl"
