"""Minimal Alpaca REST client with a hard paper-only execution boundary."""

from __future__ import annotations

from datetime import date, timedelta

import requests

from config import Config


class AlpacaClient:
    def __init__(self, cfg: Config, session=requests):
        cfg.assert_paper_only()
        self.cfg = cfg
        self.session = session

    @property
    def headers(self) -> dict:
        return {
            "APCA-API-KEY-ID": self.cfg.api_key,
            "APCA-API-SECRET-KEY": self.cfg.secret_key,
            "Accept": "application/json",
        }

    def _get(self, base: str, path: str, params=None):
        if not self.cfg.configured:
            raise RuntimeError("Alpaca paper API keys are not configured")
        response = self.session.get(
            f"{base}{path}", headers=self.headers, params=params, timeout=20
        )
        response.raise_for_status()
        return response.json()

    def account(self) -> dict:
        return self._get(self.cfg.trading_base, "/v2/account")

    def clock(self) -> dict:
        return self._get(self.cfg.trading_base, "/v2/clock")

    def positions(self) -> list[dict]:
        return self._get(self.cfg.trading_base, "/v2/positions")

    def orders(self, status="all", limit=100) -> list[dict]:
        return self._get(
            self.cfg.trading_base, "/v2/orders",
            {"status": status, "limit": limit, "nested": "true"},
        )

    def stock_snapshot(self, symbol: str) -> dict:
        return self._get(
            self.cfg.data_base, f"/v2/stocks/{symbol}/snapshot",
            {"feed": "iex"},
        )

    def option_contracts(self, underlying: str) -> list[dict]:
        today = date.today()
        payload = self._get(
            self.cfg.trading_base, "/v2/options/contracts",
            {
                "underlying_symbols": underlying,
                "status": "active",
                "expiration_date_gte": str(today + timedelta(days=self.cfg.min_dte)),
                "expiration_date_lte": str(today + timedelta(days=self.cfg.max_dte)),
                "limit": 1000,
            },
        )
        return payload.get("option_contracts", [])

    def option_chain(self, underlying: str) -> dict:
        return self._get(
            self.cfg.data_base, f"/v1beta1/options/snapshots/{underlying}",
            {"feed": "indicative", "limit": 1000},
        )

    def submit_paper_order(
        self, symbol: str, qty: int, limit_price: float, client_order_id: str,
    ) -> dict:
        if not self.cfg.paper_execution:
            raise RuntimeError("Paper execution gate is OFF")
        self.cfg.assert_paper_only()
        payload = {
            "symbol": symbol,
            "qty": str(qty),
            "side": "buy",
            "type": "limit",
            "time_in_force": "day",
            "limit_price": f"{limit_price:.2f}",
            "client_order_id": client_order_id[:128],
            "position_intent": "buy_to_open",
        }
        response = self.session.post(
            f"{self.cfg.trading_base}/v2/orders",
            headers={**self.headers, "Content-Type": "application/json"},
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
        return response.json()
