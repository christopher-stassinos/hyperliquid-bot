"""Swappable Hyperliquid perp strategies."""

from __future__ import annotations

import json

import requests

from config import Config
from models import MarketSnapshot, Signal
from precision import floor_size


class Strategy:
    def decide(self, snapshot: MarketSnapshot) -> Signal | None:
        raise NotImplementedError


class BaselineStrategy(Strategy):
    """Transparent perp momentum + liquidity screen."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def decide(self, snapshot: MarketSnapshot) -> Signal | None:
        if min(snapshot.mark_price, snapshot.mid_price, snapshot.bid, snapshot.ask) <= 0:
            return None
        if snapshot.ask <= snapshot.bid or snapshot.spread_pct <= 0:
            return None
        if snapshot.spread_pct > self.cfg.max_spread_pct:
            return None
        if snapshot.open_interest < self.cfg.min_open_interest:
            return None
        if snapshot.day_notional_volume < self.cfg.min_day_notional_volume:
            return None
        if abs(snapshot.funding) > self.cfg.max_abs_funding_rate:
            return None
        if abs(snapshot.daily_change) < self.cfg.min_daily_change_pct:
            return None

        side = "LONG" if snapshot.daily_change > 0 else "SHORT"
        momentum = min(1.0, abs(snapshot.daily_change) / 0.03)
        liquidity = min(1.0, snapshot.day_notional_volume / 500_000_000)
        spread_quality = max(0.0, 1 - snapshot.spread_pct / self.cfg.max_spread_pct)
        funding_quality = max(
            0.0,
            1 - abs(snapshot.funding) / max(self.cfg.max_abs_funding_rate, 1e-9),
        )
        score = (
            0.40 * momentum
            + 0.30 * liquidity
            + 0.20 * spread_quality
            + 0.10 * funding_quality
        )
        leverage = min(self.cfg.default_leverage, self.cfg.max_leverage, snapshot.max_leverage)
        size = floor_size(self.cfg.trade_size_usd / snapshot.mark_price, snapshot.sz_decimals)
        if size <= 0:
            return None
        if size * snapshot.mark_price < self.cfg.min_order_value_usd:
            return None
        return Signal(
            symbol=snapshot.symbol,
            action=f"OPEN_{side}",
            side=side,
            score=score,
            reference_price=snapshot.mark_price,
            size=size,
            leverage=leverage,
            thesis=(
                f"{snapshot.symbol} daily move {snapshot.daily_change:.2%}; "
                f"funding {snapshot.funding:.4%}; "
                f"spread {snapshot.spread_pct:.3%}; "
                f"OI {snapshot.open_interest:,.0f}; "
                f"day volume ${snapshot.day_notional_volume:,.0f}."
            ),
            strategy="baseline",
        )


class LocalLLMResearchStrategy(BaselineStrategy):
    def decide(self, snapshot: MarketSnapshot) -> Signal | None:
        signal = super().decide(snapshot)
        if not signal:
            return None
        prompt = {
            "snapshot": snapshot.__dict__,
            "candidate": signal.__dict__,
        }
        try:
            response = requests.post(
                self.cfg.ollama_url,
                json={
                    "model": self.cfg.ollama_model,
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.1},
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Return strict JSON with keys confidence and note. "
                                "This is a Hyperliquid futures bot; comment on execution quality and risk only."
                            ),
                        },
                        {"role": "user", "content": json.dumps(prompt)},
                    ],
                },
                timeout=30,
            )
            response.raise_for_status()
            parsed = json.loads(response.json()["message"]["content"])
            confidence = min(max(float(parsed["confidence"]), 0.0), 1.0)
            # Research can veto/de-rate deterministic alpha, never create it.
            signal.score *= confidence
            signal.thesis += f" LLM note: {str(parsed['note'])[:240]}"
            signal.strategy = "local_gpu_llm"
        except Exception:
            signal.thesis += " LLM unavailable; deterministic score retained."
        return signal


def build_strategy(cfg: Config) -> Strategy:
    if cfg.strategy == "market_maker":
        raise RuntimeError(
            "market_maker is paper-only; use paper_mm.py (scanner live path is disabled)"
        )
    if cfg.strategy == "local_gpu_llm":
        return LocalLLMResearchStrategy(cfg)
    return BaselineStrategy(cfg)
