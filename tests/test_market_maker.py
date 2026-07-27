from dataclasses import replace

import pytest

from config import Config
from market_maker import MarketMaker, PaperMarketMaker, Quote
from models import MarketSnapshot
from precision import is_valid_price


def snap(mark=118234.5, bid=None, ask=None, sz_decimals=5, funding=0.0001):
    bid = mark - 5.5 if bid is None else bid
    ask = mark + 5.5 if ask is None else ask
    return MarketSnapshot(
        symbol="BTC", mark_price=mark, mid_price=(bid + ask) / 2,
        oracle_price=mark, prev_day_price=mark / 1.01, daily_change=0.01,
        funding=funding, premium=0.0, open_interest=2_000_000,
        day_notional_volume=1_000_000_000, bid=bid, ask=ask,
        spread_pct=(ask - bid) / mark, sz_decimals=sz_decimals, max_leverage=25,
    )


def cfg(**kwargs):
    base = Config(strategy="market_maker", paper_trading=True)
    return replace(base, **kwargs)


def test_quotes_are_passive_valid_ticks_at_realistic_price():
    quotes = MarketMaker(cfg()).quotes(snap(), inventory_size=0)
    assert {q.side for q in quotes} == {"BUY", "SELL"}
    bid = next(q for q in quotes if q.side == "BUY")
    ask = next(q for q in quotes if q.side == "SELL")
    assert bid.price <= 118229.0
    assert ask.price >= 118240.0
    assert bid.price < ask.price
    assert is_valid_price(bid.price, 5)
    assert is_valid_price(ask.price, 5)
    assert bid.post_only and ask.post_only


def test_inventory_skew_discourages_more_long_inventory():
    maker = MarketMaker(cfg(mm_max_inventory_usd=500, mm_inventory_skew_bps=8))
    flat = maker.quotes(snap(), 0)
    long = maker.quotes(snap(), 0.003)
    assert next(q.price for q in long if q.side == "BUY") < next(q.price for q in flat if q.side == "BUY")
    assert next(q.price for q in long if q.side == "SELL") < next(q.price for q in flat if q.side == "SELL")


def test_inventory_cap_suppresses_risk_increasing_side():
    maker = MarketMaker(cfg(mm_max_inventory_usd=200, mm_quote_size_usd=100))
    quotes = maker.quotes(snap(), inventory_size=0.002)
    assert [q.side for q in quotes] == ["SELL"]


def test_quote_sizes_are_floored_and_meet_minimum():
    quotes = MarketMaker(cfg(mm_quote_size_usd=150)).quotes(snap(), 0)
    assert quotes
    for quote in quotes:
        assert quote.size * quote.price <= 150
        assert quote.size * quote.price >= 10


def test_crossed_or_missing_book_fails_closed():
    maker = MarketMaker(cfg())
    with pytest.raises(ValueError):
        maker.quotes(snap(bid=118240, ask=118230), 0)


def test_nan_market_data_fails_closed():
    maker = MarketMaker(cfg())
    with pytest.raises(ValueError):
        maker.quotes(snap(mark=float("nan")), 0)


def test_trend_guard_stops_catching_a_falling_market():
    maker = MarketMaker(cfg(mm_trend_guard_bps=3))
    falling = maker.quotes(snap(), 0, momentum_bps=-4)
    rising = maker.quotes(snap(), 0, momentum_bps=4)
    assert all(q.side != "BUY" for q in falling)
    assert all(q.side != "SELL" for q in rising)


def test_paper_fill_requires_market_to_trade_through_quote():
    engine = PaperMarketMaker(cfg(mm_quote_size_usd=100), initial_cash=10_000)
    first = engine.step(snap())
    assert first["fills"] == []
    buy_price = next(q.price for q in first["quotes"] if q.side == "BUY")
    unchanged = engine.step(snap(mark=118234.7, bid=118229.2, ask=118240.2))
    assert unchanged["fills"] == []
    crossed = engine.step(snap(mark=buy_price - 2, bid=buy_price - 3, ask=buy_price - 1))
    assert any(fill.side == "BUY" for fill in crossed["fills"])


def test_paper_fills_charge_conservative_maker_fee():
    engine = PaperMarketMaker(cfg(mm_quote_size_usd=100, mm_maker_fee_rate=0.00015), initial_cash=10_000)
    first = engine.step(snap())
    buy_price = next(q.price for q in first["quotes"] if q.side == "BUY")
    result = engine.step(snap(mark=buy_price - 2, bid=buy_price - 3, ask=buy_price - 1))
    fill = result["fills"][0]
    assert fill.fee > 0
    assert engine.account.fees_paid == pytest.approx(fill.fee)


def test_cancel_replace_leaves_only_latest_quotes():
    engine = PaperMarketMaker(cfg(), initial_cash=10_000)
    engine.step(snap())
    old_ids = {order.order_id for order in engine.open_orders}
    engine.step(snap(mark=118300, bid=118294, ask=118306))
    new_ids = {order.order_id for order in engine.open_orders}
    assert old_ids.isdisjoint(new_ids)
    assert len(new_ids) <= 2


def test_daily_loss_halts_paper_quoting(tmp_path):
    engine = PaperMarketMaker(
        cfg(max_daily_loss=1, halt_file=str(tmp_path / "HALT"),
            mm_quote_size_usd=500, mm_max_inventory_usd=1000),
        initial_cash=10_000,
    )
    engine.account.realized_pnl = -2
    result = engine.step(snap())
    assert result["status"] == "HALTED"
    assert not engine.open_orders
    assert (tmp_path / "HALT").exists()


def test_funding_is_prorated_by_paper_step_duration():
    engine = PaperMarketMaker(cfg(mm_step_seconds=30), initial_cash=10_000)
    engine.account.inventory_size = 0.001
    engine.account.average_entry = 118234.5
    engine.step(snap(funding=0.001))
    expected = 0.001 * 118234.5 * 0.001 * 30 / 3600
    assert engine.account.funding_paid == pytest.approx(expected)


def test_unrealized_loss_also_triggers_daily_halt(tmp_path):
    engine = PaperMarketMaker(
        cfg(max_daily_loss=1, halt_file=str(tmp_path / "HALT")), initial_cash=10_000
    )
    engine.account.inventory_size = 0.001
    engine.account.average_entry = 118234.5
    result = engine.step(snap(mark=116000, bid=115995, ask=116005))
    assert result["status"] == "HALTED"
    assert (tmp_path / "HALT").exists()


def test_soak_report_is_deterministic_and_never_claims_live():
    series = [snap(mark=118234.5 + ((i % 7) - 3) * 8.25) for i in range(200)]
    first = PaperMarketMaker(cfg(), initial_cash=10_000).run(series)
    second = PaperMarketMaker(cfg(), initial_cash=10_000).run(series)
    assert first == second
    assert first["mode"] == "PAPER"
    assert first["steps"] == 200
    assert "live" not in first["mode"].lower()
