"""No-auth public market-data adapters.

The sources are intentionally read-only. This module has no POST method, no
wallet integration, and no broker order endpoint.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone
from urllib.parse import quote

import requests

from config import Config


class PublicDataClient:
    def __init__(self, cfg: Config, session=requests):
        self.cfg = cfg
        self.session = session
        self.headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 options-research-lab/1.0",
        }

    def _get(self, url: str, params=None) -> dict:
        response = self.session.get(
            url, params=params, headers=self.headers, timeout=20
        )
        response.raise_for_status()
        return response.json()

    def stock_snapshot(self, symbol: str) -> dict:
        payload = self._get(
            f"{self.cfg.yahoo_chart_base}/{quote(symbol)}",
            {"range": "5d", "interval": "1d", "events": "div,splits"},
        )
        result = payload["chart"]["result"][0]
        quote_row = result["indicators"]["quote"][0]
        closes = [float(x) for x in quote_row.get("close", []) if x is not None]
        volumes = [float(x) for x in quote_row.get("volume", []) if x is not None]
        if not closes:
            raise ValueError(f"no public quote for {symbol}")
        price = closes[-1]
        previous = closes[-2] if len(closes) > 1 else price
        return {
            "symbol": symbol,
            "price": price,
            "previous_close": previous,
            "change": price / previous - 1 if previous else 0.0,
            "volume": volumes[-1] if volumes else 0.0,
            "source": "yahoo_public",
            "raw": result,
        }

    def option_chain(self, underlying: str) -> list[dict]:
        payload = self._get(
            f"{self.cfg.cboe_options_base}/{quote(underlying)}.json"
        )
        data = payload.get("data") or {}
        rows = []
        for item in data.get("options", []):
            parsed = parse_occ_symbol(str(item.get("option") or ""))
            if not parsed:
                continue
            option_type, strike, expiration = parsed
            dte = (date.fromisoformat(expiration) - date.today()).days
            if not self.cfg.min_dte <= dte <= self.cfg.max_dte:
                continue
            bid, ask = float(item.get("bid") or 0), float(item.get("ask") or 0)
            row = {
                "underlying": underlying,
                "symbol": str(item["option"]),
                "option_type": option_type,
                "strike": strike,
                "expiration": expiration,
                "bid": bid,
                "ask": ask,
                "delta": float(item.get("delta") or 0),
                "gamma": float(item.get("gamma") or 0),
                "theta": float(item.get("theta") or 0),
                "vega": float(item.get("vega") or 0),
                "iv": float(item.get("iv") or 0),
                "open_interest": int(item.get("open_interest") or 0),
                "raw": {"source": "cboe_delayed", **item},
            }
            if row["symbol"] and ask > 0:
                rows.append(row)
        return rows

    def crypto_snapshot(self, symbol: str) -> dict:
        pair = {
            "BTC/USD": "XBTUSD",
            "ETH/USD": "ETHUSD",
            "SOL/USD": "SOLUSD",
        }.get(symbol, symbol.replace("/", ""))
        payload = self._get(f"{self.cfg.kraken_base}/Ticker", {"pair": pair})
        if payload.get("error"):
            raise ValueError("; ".join(payload["error"]))
        ticker = next(iter(payload["result"].values()))
        price = float(ticker["c"][0])
        open_price = float(ticker["o"])
        return {
            "symbol": symbol,
            "price": price,
            "previous_close": open_price,
            "change": price / open_price - 1 if open_price else 0.0,
            "volume": float(ticker["v"][1]),
            "source": "kraken_public",
            "raw": ticker,
        }


def estimate_delta(
    spot: float, strike: float, dte: int, iv: float, option_type: str
) -> float:
    """Black-Scholes delta estimate for screening when public feeds omit Greeks."""
    if spot <= 0 or strike <= 0 or iv <= 0:
        return 0.0
    years = max(dte / 365.0, 1 / 365.0)
    d1 = (math.log(spot / strike) + 0.5 * iv * iv * years) / (
        iv * math.sqrt(years)
    )
    call_delta = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    return call_delta if option_type == "call" else call_delta - 1


def parse_occ_symbol(symbol: str) -> tuple[str, float, str] | None:
    match = re.match(r"^.+?(\d{6})([CP])(\d{8})$", symbol)
    if not match:
        return None
    yymmdd, side, strike_code = match.groups()
    expiration = datetime.strptime(yymmdd, "%y%m%d").date().isoformat()
    return (
        "call" if side == "C" else "put",
        int(strike_code) / 1000,
        expiration,
    )
