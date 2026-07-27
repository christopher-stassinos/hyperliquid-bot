"""Inventory-aware market making and conservative paper execution.

This module never talks to Hyperliquid. A paper fill requires the next observed
book to trade completely through a resting quote; touching the quote is not
sufficient. That intentionally understates fills and charges a positive maker
fee instead of assuming a rebate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Iterable

from config import Config
from models import MarketSnapshot
from precision import ceil_price, floor_price, floor_size, is_valid_price, valid_price_increment


@dataclass(frozen=True)
class Quote:
    symbol: str
    side: str
    price: float
    size: float
    post_only: bool = True


@dataclass(frozen=True)
class PaperOrder:
    order_id: int
    quote: Quote


@dataclass(frozen=True)
class PaperFill:
    order_id: int
    symbol: str
    side: str
    price: float
    size: float
    fee: float


@dataclass
class PaperAccount:
    initial_cash: float
    cash: float
    inventory_size: float = 0.0
    average_entry: float = 0.0
    realized_pnl: float = 0.0
    fees_paid: float = 0.0
    funding_paid: float = 0.0
    peak_equity: float = 0.0
    max_drawdown: float = 0.0

    def equity(self, mark: float) -> float:
        unrealized = self.inventory_size * (mark - self.average_entry)
        return self.cash + unrealized


class MarketMaker:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    @staticmethod
    def _effective_tick(price: float, sz_decimals: int) -> float:
        integer_digits = max(len(str(int(abs(price)))), 1)
        sig_tick = 10.0 ** max(integer_digits - 5, 0)
        decimal_tick = 10.0 ** -max(6 - sz_decimals, 0)
        return max(sig_tick, decimal_tick)

    def quotes(
        self,
        snapshot: MarketSnapshot,
        inventory_size: float,
        average_entry: float = 0.0,
        volatility_bps: float = 0.0,
        momentum_bps: float = 0.0,
    ) -> list[Quote]:
        prices = (snapshot.bid, snapshot.ask, snapshot.mid_price, snapshot.mark_price)
        if not all(math.isfinite(value) and value > 0 for value in prices):
            raise ValueError("missing or non-finite market data")
        if snapshot.ask <= snapshot.bid:
            raise ValueError("crossed market data")
        if abs(snapshot.funding) > self.cfg.max_abs_funding_rate:
            return []

        inventory_usd = inventory_size * snapshot.mid_price
        ratio = max(-1.0, min(1.0, inventory_usd / self.cfg.mm_max_inventory_usd))
        reservation = snapshot.mid_price * (
            1 - ratio * self.cfg.mm_inventory_skew_bps / 10_000
        )
        observed_half = (snapshot.ask - snapshot.bid) / (2 * snapshot.mid_price)
        half_spread = max(
            observed_half,
            self.cfg.mm_min_spread_bps / 20_000,
            volatility_bps * self.cfg.mm_volatility_multiplier / 10_000,
        )
        step = valid_price_increment(snapshot.mid_price, snapshot.sz_decimals)

        raw_bid = min(reservation * (1 - half_spread), snapshot.bid - step)
        raw_ask = max(reservation * (1 + half_spread), snapshot.ask + step)
        exit_edge = 2 * self.cfg.mm_maker_fee_rate + self.cfg.mm_min_edge_bps / 10_000
        if average_entry > 0 and inventory_size > 0:
            raw_ask = max(raw_ask, average_entry * (1 + exit_edge))
        elif average_entry > 0 and inventory_size < 0:
            raw_bid = min(raw_bid, average_entry * (1 - exit_edge))
        bid = floor_price(raw_bid, snapshot.sz_decimals)
        ask = ceil_price(raw_ask, snapshot.sz_decimals)
        while bid >= snapshot.ask:
            bid = floor_price(bid - step, snapshot.sz_decimals)
        while ask <= snapshot.bid:
            ask = ceil_price(ask + step, snapshot.sz_decimals)
        if not is_valid_price(bid, snapshot.sz_decimals) or not is_valid_price(
            ask, snapshot.sz_decimals
        ):
            raise ValueError("could not construct valid maker ticks")
        if bid >= ask:
            raise ValueError("maker quotes would cross")

        quotes: list[Quote] = []
        for side, price in (("BUY", bid), ("SELL", ask)):
            if (
                side == "BUY"
                and momentum_bps < -self.cfg.mm_trend_guard_bps
                and inventory_size >= 0
            ):
                continue
            if (
                side == "SELL"
                and momentum_bps > self.cfg.mm_trend_guard_bps
                and inventory_size <= 0
            ):
                continue
            projected = inventory_usd + (
                self.cfg.mm_quote_size_usd if side == "BUY" else -self.cfg.mm_quote_size_usd
            )
            if abs(projected) > self.cfg.mm_max_inventory_usd:
                continue
            size = floor_size(self.cfg.mm_quote_size_usd / price, snapshot.sz_decimals)
            notional = size * price
            if size <= 0 or notional < self.cfg.min_order_value_usd:
                continue
            quotes.append(Quote(snapshot.symbol, side, price, size))
        return quotes


class PaperMarketMaker:
    def __init__(self, cfg: Config, initial_cash: float = 10_000.0):
        if not cfg.paper_trading:
            raise ValueError("PaperMarketMaker requires PAPER_TRADING=true")
        self.cfg = cfg
        self.maker = MarketMaker(cfg)
        self.account = PaperAccount(initial_cash, initial_cash, peak_equity=initial_cash)
        self.open_orders: list[PaperOrder] = []
        self.fills: list[PaperFill] = []
        self.next_order_id = 1
        self.steps = 0
        self.previous_mark = 0.0
        self.volatility_bps = 0.0
        self.momentum_bps = 0.0
        self.halted = False

    def _fill(self, order: PaperOrder) -> PaperFill:
        quote = order.quote
        fee = quote.price * quote.size * self.cfg.mm_maker_fee_rate
        signed = quote.size if quote.side == "BUY" else -quote.size
        old = self.account.inventory_size
        realized = 0.0

        if old == 0 or old * signed > 0:
            total = abs(old) + abs(signed)
            self.account.average_entry = (
                (abs(old) * self.account.average_entry + abs(signed) * quote.price) / total
            )
        else:
            closing = min(abs(old), abs(signed))
            realized = (
                (quote.price - self.account.average_entry) * closing
                if old > 0
                else (self.account.average_entry - quote.price) * closing
            )
            if abs(signed) > abs(old):
                self.account.average_entry = quote.price
            elif abs(signed) == abs(old):
                self.account.average_entry = 0.0

        self.account.inventory_size = old + signed
        self.account.realized_pnl += realized
        self.account.fees_paid += fee
        self.account.cash += realized - fee
        fill = PaperFill(
            order.order_id, quote.symbol, quote.side, quote.price, quote.size, fee
        )
        self.fills.append(fill)
        return fill

    def _apply_funding(self, snapshot: MarketSnapshot) -> None:
        payment = (
            self.account.inventory_size
            * snapshot.mark_price
            * snapshot.funding
            * self.cfg.mm_step_seconds
            / 3600
        )
        self.account.funding_paid += payment
        self.account.cash -= payment

    def _loss(self, mark: float) -> float:
        realized_net = (
            self.account.realized_pnl
            - self.account.fees_paid
            - self.account.funding_paid
        )
        equity_change = self.account.equity(mark) - self.account.initial_cash
        return min(realized_net, equity_change)

    def _halt(self, reason: str) -> None:
        self.halted = True
        self.open_orders = []
        try:
            Path(self.cfg.halt_file).write_text(f"PAPER HALT: {reason}\n", encoding="utf-8")
        except OSError:
            pass

    def step(self, snapshot: MarketSnapshot) -> dict:
        self.steps += 1
        if self.halted or Path(self.cfg.halt_file).exists():
            self.halted = True
            self.open_orders = []
            return {
                "status": "HALTED",
                "fills": [],
                "quotes": [],
                "equity": self.account.equity(snapshot.mark_price),
            }
        if self.previous_mark > 0:
            signed_move_bps = (snapshot.mark_price / self.previous_mark - 1) * 10_000
            move_bps = abs(signed_move_bps)
            self.volatility_bps = 0.9 * self.volatility_bps + 0.1 * move_bps
            self.momentum_bps = 0.7 * self.momentum_bps + 0.3 * signed_move_bps
        self.previous_mark = snapshot.mark_price
        fills: list[PaperFill] = []
        for order in self.open_orders:
            quote = order.quote
            traded_through = (
                snapshot.ask <= quote.price if quote.side == "BUY" else snapshot.bid >= quote.price
            )
            if traded_through:
                fills.append(self._fill(order))
        self.open_orders = []
        self._apply_funding(snapshot)

        equity = self.account.equity(snapshot.mark_price)
        self.account.peak_equity = max(self.account.peak_equity, equity)
        self.account.max_drawdown = max(
            self.account.max_drawdown, self.account.peak_equity - equity
        )
        if self._loss(snapshot.mark_price) <= -abs(self.cfg.max_daily_loss):
            self._halt("daily loss limit reached")
            return {"status": "HALTED", "fills": fills, "quotes": [], "equity": equity}
        if Path(self.cfg.halt_file).exists():
            return {"status": "HALTED", "fills": fills, "quotes": [], "equity": equity}

        quotes = self.maker.quotes(
            snapshot,
            self.account.inventory_size,
            self.account.average_entry,
            self.volatility_bps,
            self.momentum_bps,
        )
        for quote in quotes:
            self.open_orders.append(PaperOrder(self.next_order_id, quote))
            self.next_order_id += 1
        return {"status": "QUOTING", "fills": fills, "quotes": quotes, "equity": equity}

    def report(self, mark: float) -> dict:
        return {
            "mode": "PAPER",
            "steps": self.steps,
            "fills": len(self.fills),
            "cash": round(self.account.cash, 8),
            "equity": round(self.account.equity(mark), 8),
            "inventory_size": round(self.account.inventory_size, 12),
            "realized_pnl": round(self.account.realized_pnl, 8),
            "fees_paid": round(self.account.fees_paid, 8),
            "funding_paid": round(self.account.funding_paid, 8),
            "max_drawdown": round(self.account.max_drawdown, 8),
            "open_orders": [asdict(order) for order in self.open_orders],
        }

    def run(self, snapshots: Iterable[MarketSnapshot]) -> dict:
        last_mark = 0.0
        for snapshot in snapshots:
            last_mark = snapshot.mark_price
            self.step(snapshot)
        return self.report(last_mark)
