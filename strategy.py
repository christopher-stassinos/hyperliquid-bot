"""Swappable options research strategies. No strategy can submit an order."""

from __future__ import annotations

import json

import requests

from config import Config
from models import OptionQuote, Signal


class Strategy:
    def decide(
        self, underlying: str, price: float, daily_change: float,
        chain: list[OptionQuote],
    ) -> Signal | None:
        raise NotImplementedError


class BaselineStrategy(Strategy):
    """Transparent momentum + liquidity screen; research baseline, not alpha."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def decide(self, underlying, price, daily_change, chain):
        direction = "call" if daily_change > 0.003 else "put" if daily_change < -0.003 else ""
        if not direction:
            return None
        candidates = [
            q for q in chain
            if q.option_type == direction
            and q.ask > 0
            and q.ask * 100 <= self.cfg.max_premium_per_trade
            and q.spread_pct <= self.cfg.max_spread_pct
            and q.open_interest >= self.cfg.min_open_interest
        ]
        if not candidates:
            return None
        target = self.cfg.target_delta if direction == "call" else -self.cfg.target_delta
        quote = min(candidates, key=lambda q: abs(q.delta - target))
        liquidity = min(1.0, quote.open_interest / 1000)
        momentum = min(1.0, abs(daily_change) / 0.02)
        spread_quality = max(0.0, 1 - quote.spread_pct / self.cfg.max_spread_pct)
        score = 0.45 * momentum + 0.30 * liquidity + 0.25 * spread_quality
        return Signal(
            underlying, quote.symbol, f"BUY_{direction.upper()}", score,
            quote.ask * 100, 1,
            (
                f"{underlying} daily move {daily_change:.2%}; "
                f"delta {quote.delta:.2f}, IV {quote.iv:.1%}, "
                f"spread {quote.spread_pct:.1%}, OI {quote.open_interest}."
            ),
            "baseline",
        )


class LocalLLMResearchStrategy(BaselineStrategy):
    """GPU-backed explanation/ranking layer; deterministic filters remain primary."""

    def decide(self, underlying, price, daily_change, chain):
        signal = super().decide(underlying, price, daily_change, chain)
        if not signal:
            return None
        prompt = {
            "underlying": underlying, "price": price,
            "daily_change": daily_change, "candidate": signal.__dict__,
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
                                "This is paper-options research; never suggest live execution."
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
            signal.score = 0.7 * signal.score + 0.3 * confidence
            signal.thesis += f" GPU research note: {str(parsed['note'])[:240]}"
            signal.strategy = "local_gpu_llm"
        except Exception:
            signal.thesis += " GPU research unavailable; deterministic score retained."
        return signal


def build_strategy(cfg: Config) -> Strategy:
    if cfg.strategy == "local_gpu_llm":
        return LocalLLMResearchStrategy(cfg)
    return BaselineStrategy(cfg)

