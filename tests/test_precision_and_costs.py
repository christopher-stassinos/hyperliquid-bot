from dataclasses import replace
import time

import pytest

from config import Config
from models import MarketSnapshot, Signal
from precision import (
    ceil_price,
    floor_price,
    floor_size,
    is_valid_price,
    round_price,
    round_stop_price,
)
from risk import approve
from scanner import FixtureClient, scan_once
from store import Store
from strategy import BaselineStrategy

NOW_MS = int(time.time() * 1000)


def snap(symbol="BTC", mark=100.0, sz_decimals=3):
    return MarketSnapshot(
        symbol=symbol, mark_price=mark, mid_price=mark, oracle_price=mark,
        prev_day_price=mark / 1.01, daily_change=0.01, funding=0.0001,
        premium=0.0, open_interest=2_000_000, day_notional_volume=1_000_000_000,
        bid=mark - mark * 0.0001, ask=mark + mark * 0.0001, spread_pct=0.0002,
        sz_decimals=sz_decimals, max_leverage=25,
    )


def cfg(**kwargs):
    base = Config(
        perp_watchlist=("BTC",), db_path=":memory:", min_signal_score=0.1,
        strategy="baseline",
        max_open_positions=1, hyperliquid_live_trading=True,
        hyperliquid_account_address="0xabc", hyperliquid_secret_key="0x123",
    )
    return replace(base, **kwargs)


class VenueClient(FixtureClient):
    def __init__(self, *args, sz_decimals=5, **kwargs):
        super().__init__(*args, **kwargs)
        self.sz_decimals = sz_decimals

    def place_stop_order(self, symbol, position_side, size, trigger_price):
        self.stop_orders.append((symbol, position_side, size, trigger_price))
        if not is_valid_price(trigger_price, self.sz_decimals):
            return {"status": "ok", "response": {"data": {"statuses": [
                {"error": "Price must be divisible by tick size."}]}}}
        return {"status": "ok", "response": {"data": {"statuses": [
            {"resting": {"oid": 987}}]}}}


@pytest.mark.parametrize("mark,sz_decimals", [
    (118234.5, 5), (95431.2, 5), (3847.6, 4),
    (2512.35, 4), (187.42, 2), (143.87, 2),
])
def test_stop_trigger_is_a_valid_tick_at_realistic_prices(mark, sz_decimals):
    raw = mark * 0.98
    assert not is_valid_price(raw, sz_decimals)
    rounded = round_stop_price(raw, sz_decimals, "LONG", mark)
    assert is_valid_price(rounded, sz_decimals)
    assert rounded < mark


@pytest.mark.parametrize("mark,sz_decimals", [(118234.5, 5), (187.42, 2)])
def test_short_stop_stays_above_entry(mark, sz_decimals):
    rounded = round_stop_price(mark * 1.02, sz_decimals, "SHORT", mark)
    assert is_valid_price(rounded, sz_decimals)
    assert rounded > mark


def test_realistic_price_does_not_trigger_emergency_close():
    client = VenueClient({"BTC": snap(mark=118234.5, sz_decimals=5)}, sz_decimals=5)
    scan_once(cfg(), Store(":memory:"), client)
    assert len(client.placed_orders) == 1
    assert client.closed_positions == []
    assert is_valid_price(client.stop_orders[0][3], 5)


def test_stop_rejection_engages_halt_file(tmp_path):
    halt = tmp_path / "HALT"
    class RejectStop(FixtureClient):
        def place_stop_order(self, *args):
            return {"status": "ok", "response": {"data": {"statuses": [{"error": "bad trigger"}]}}}
    client = RejectStop({"BTC": snap()})
    scan_once(cfg(halt_file=str(halt)), Store(":memory:"), client)
    assert client.closed_positions
    assert halt.exists()


def test_integer_prices_are_always_valid():
    assert is_valid_price(118000.0, 5)
    assert is_valid_price(123456.0, 5)
    assert not is_valid_price(12345.6, 5)


def test_size_is_floored_not_rounded_up():
    assert floor_size(1.5, 0) == 1.0
    assert floor_size(0.00127999, 5) == 0.00127


def test_notional_never_exceeds_configured_trade_size():
    signal = BaselineStrategy(cfg(trade_size_usd=150.0)).decide(snap(mark=100.0, sz_decimals=0))
    assert signal is not None
    assert signal.reference_price * signal.size <= 150.0


def test_orders_below_venue_minimum_are_not_generated():
    assert BaselineStrategy(cfg(trade_size_usd=20.0)).decide(snap(mark=150.0, sz_decimals=0)) is None


def test_price_rounding_respects_significant_figures():
    assert round_price(118234.56, 5) == 118230.0
    assert round_price(0.0012345, 1) == 0.00123


def test_directional_maker_rounding_never_moves_inward():
    raw = 118234.56
    bid = floor_price(raw, 5)
    ask = ceil_price(raw, 5)
    assert bid <= raw <= ask
    assert bid == 118230.0
    assert ask == 118240.0
    assert is_valid_price(bid, 5) and is_valid_price(ask, 5)


def test_realized_pnl_is_net_of_fees():
    store = Store(":memory:")
    store.sync_fills([{"tid": "1", "time": NOW_MS, "coin": "BTC", "side": "B",
                       "px": 100, "sz": 1, "closedPnl": -100.0, "fee": 5.0}])
    assert store.daily_realized_pnl() == -105.0


def test_fee_free_fill_still_counts():
    store = Store(":memory:")
    store.sync_fills([{"tid": "2", "time": NOW_MS, "coin": "BTC", "side": "B",
                       "px": 100, "sz": 1, "closedPnl": -50.0}])
    assert store.daily_realized_pnl() == -50.0


def test_slippage_cannot_swamp_the_stop():
    with pytest.raises(ValueError, match="slippage"):
        cfg(slippage_pct=0.01, stop_loss_pct=0.02)


@pytest.mark.parametrize("kwargs", [
    {"trade_size_usd": 5.0},
    {"trade_size_usd": 600.0, "max_position_notional_usd": 500.0},
    {"default_leverage": 20, "max_leverage": 5},
    {"max_daily_loss": 0.0},
    {"max_orders_per_scan": 0},
])
def test_contradictory_config_is_rejected(kwargs):
    with pytest.raises(ValueError):
        cfg(**kwargs)


def test_daily_loss_uses_absolute_magnitude():
    signal = Signal(symbol="BTC", action="OPEN_LONG", side="LONG", score=0.9,
                    reference_price=100.0, size=1.0, leverage=3, thesis="t",
                    strategy="baseline")
    approved, reason = approve(cfg(max_daily_loss=150.0), signal, 0, -200.0, 0.0)
    assert not approved and "daily loss" in reason
