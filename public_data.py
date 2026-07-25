"""Hyperliquid market-data and execution adapter."""

from __future__ import annotations

from typing import Any

import eth_account
from eth_account.signers.local import LocalAccount
from hyperliquid.exchange import Exchange
from hyperliquid.info import Info

from config import Config
from models import MarketSnapshot, PositionSnapshot
from precision import is_valid_price, round_price


def response_status(response: dict[str, Any] | None) -> tuple[bool, str, str | None]:
    """Parse the application status Hyperliquid returns inside HTTP 200."""
    response = response or {}
    if response.get("status") != "ok":
        return False, str(response.get("response") or response.get("status") or "unknown error"), None
    statuses = (((response.get("response") or {}).get("data") or {}).get("statuses") or [])
    if not statuses:
        return False, "missing venue order status", None
    first = statuses[0]
    if "error" in first:
        return False, str(first["error"]), None
    for state in ("filled", "resting"):
        if state in first:
            oid = first[state].get("oid")
            return True, state, str(oid) if oid is not None else None
    return False, f"unknown venue status: {first}", None


class HyperliquidClient:
    def __init__(self, cfg: Config, info: Info | None = None, exchange: Exchange | None = None):
        self.cfg = cfg
        self.info = info or Info(cfg.hyperliquid_base_url, skip_ws=True)
        self.exchange = exchange
        self._meta_lookup: dict[str, dict[str, Any]] = {}
        for item in self.info.meta()["universe"]:
            self._meta_lookup[item["name"]] = item

    @property
    def execution_enabled(self) -> bool:
        return self.exchange is not None and self.cfg.execution_enabled

    @classmethod
    def from_config(cls, cfg: Config) -> "HyperliquidClient":
        info = Info(cfg.hyperliquid_base_url, skip_ws=True)
        exchange = None
        if cfg.configured:
            account: LocalAccount = eth_account.Account.from_key(cfg.hyperliquid_secret_key)
            exchange = Exchange(
                account,
                cfg.hyperliquid_base_url,
                account_address=cfg.hyperliquid_account_address,
            )
        return cls(cfg, info=info, exchange=exchange)

    def _asset_ctx(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        meta, contexts = self.info.meta_and_asset_ctxs()
        universe = {
            item["name"]: item
            for item in meta["universe"]
            if not item.get("isDelisted")
        }
        ctx_map = {
            item["name"]: context
            for item, context in zip(meta["universe"], contexts)
            if item["name"] in universe
        }
        return universe, ctx_map

    def market_snapshot(self, symbol: str) -> MarketSnapshot:
        universe, ctx_map = self._asset_ctx()
        meta = universe[symbol]
        ctx = ctx_map[symbol]
        book = self.info.l2_snapshot(symbol)
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid = float(bids[0]["px"]) if bids else float(ctx.get("midPx") or 0)
        ask = float(asks[0]["px"]) if asks else float(ctx.get("midPx") or 0)
        mark = float(ctx.get("markPx") or ctx.get("midPx") or 0)
        mid = float(ctx.get("midPx") or mark)
        prev_day = float(ctx.get("prevDayPx") or mark)
        if not bids or not asks or min(bid, ask, mid, mark) <= 0 or ask <= bid:
            raise ValueError(f"incomplete or crossed market data for {symbol}")
        spread_pct = (ask - bid) / mid
        return MarketSnapshot(
            symbol=symbol,
            mark_price=mark,
            mid_price=mid,
            oracle_price=float(ctx.get("oraclePx") or mark),
            prev_day_price=prev_day,
            daily_change=(mark / prev_day - 1) if prev_day else 0.0,
            funding=float(ctx.get("funding") or 0.0),
            premium=float(ctx.get("premium") or 0.0),
            open_interest=float(ctx.get("openInterest") or 0.0),
            day_notional_volume=float(ctx.get("dayNtlVlm") or 0.0),
            bid=bid,
            ask=ask,
            spread_pct=spread_pct,
            sz_decimals=int(meta["szDecimals"]),
            max_leverage=int(meta.get("maxLeverage") or 1),
        )

    def user_state(self) -> dict[str, Any]:
        return self.info.user_state(self.cfg.hyperliquid_account_address)

    def open_orders(self) -> list[dict[str, Any]]:
        return self.info.open_orders(self.cfg.hyperliquid_account_address)

    def user_fills(self) -> list[dict[str, Any]]:
        return self.info.user_fills(self.cfg.hyperliquid_account_address)

    def sync_positions(self) -> list[PositionSnapshot]:
        if not self.cfg.hyperliquid_account_address:
            return []
        state = self.user_state()
        positions: list[PositionSnapshot] = []
        for wrapped in state.get("assetPositions", []):
            position = wrapped.get("position", {})
            size = float(position.get("szi") or 0.0)
            if size == 0:
                continue
            positions.append(
                PositionSnapshot(
                    symbol=position["coin"],
                    side="LONG" if size > 0 else "SHORT",
                    size=abs(size),
                    entry_price=float(position.get("entryPx") or 0.0),
                    mark_price=float(position.get("markPx") or position.get("entryPx") or 0.0),
                    position_value=float(position.get("positionValue") or 0.0),
                    margin_used=float(position.get("marginUsed") or 0.0),
                    unrealized_pnl=float(position.get("unrealizedPnl") or 0.0),
                    leverage_type=str(position.get("leverage", {}).get("type") or "cross"),
                    leverage_value=float(position.get("leverage", {}).get("value") or 0.0),
                )
            )
        return positions

    def ensure_leverage(self, symbol: str, leverage: int) -> dict[str, Any] | None:
        if not self.execution_enabled:
            return None
        capped = min(leverage, int(self._meta_lookup[symbol].get("maxLeverage") or leverage))
        return self.exchange.update_leverage(capped, symbol, is_cross=True)

    def place_market_order(self, symbol: str, side: str, size: float, leverage: int) -> dict[str, Any]:
        if not self.execution_enabled:
            raise RuntimeError("live execution is disabled")
        leverage_response = self.ensure_leverage(symbol, leverage)
        if not leverage_response or leverage_response.get("status") != "ok":
            raise RuntimeError(f"leverage update rejected: {leverage_response}")
        return self.exchange.market_open(
            symbol,
            is_buy=side.upper() == "LONG",
            sz=size,
            slippage=self.cfg.slippage_pct,
        )

    def place_stop_order(self, symbol: str, position_side: str, size: float, trigger_price: float) -> dict[str, Any]:
        if not self.execution_enabled:
            raise RuntimeError("live execution is disabled")
        sz_decimals = int((self._meta_lookup.get(symbol) or {}).get("szDecimals") or 0)
        price = round_price(trigger_price, sz_decimals)
        if not is_valid_price(price, sz_decimals):
            raise ValueError(f"stop trigger {trigger_price} is not a valid tick for {symbol}")
        return self.exchange.order(
            symbol,
            is_buy=position_side.upper() == "SHORT",
            sz=size,
            limit_px=price,
            order_type={"trigger": {"triggerPx": price, "isMarket": True, "tpsl": "sl"}},
            reduce_only=True,
        )

    def close_position(self, symbol: str, size: float | None = None) -> dict[str, Any]:
        if not self.execution_enabled:
            raise RuntimeError("live execution is disabled")
        return self.exchange.market_close(symbol, sz=size, slippage=self.cfg.slippage_pct)

    def cancel_order(self, symbol: str, order_id: int) -> dict[str, Any]:
        if not self.execution_enabled:
            raise RuntimeError("live execution is disabled")
        return self.exchange.cancel(symbol, order_id)
