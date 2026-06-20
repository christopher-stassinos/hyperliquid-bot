from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default=False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    """Credential-free public-data and local paper-trading configuration."""

    yahoo_chart_base: str = "https://query1.finance.yahoo.com/v8/finance/chart"
    cboe_options_base: str = "https://cdn.cboe.com/api/global/delayed_quotes/options"
    kraken_base: str = "https://api.kraken.com/0/public"
    strategy: str = field(
        default_factory=lambda: os.getenv("OPTIONS_STRATEGY", "baseline")
    )
    stock_watchlist: tuple[str, ...] = ("SPY", "QQQ", "IWM", "AAPL", "NVDA")
    crypto_watchlist: tuple[str, ...] = ("BTC/USD", "ETH/USD", "SOL/USD")
    min_dte: int = 7
    max_dte: int = 35
    target_delta: float = 0.35
    max_spread_pct: float = 0.20
    min_open_interest: int = 25
    max_premium_per_trade: float = 150.0
    max_open_positions: int = 4
    max_daily_loss: float = 100.0
    min_signal_score: float = 0.65
    slippage_pct: float = 0.01
    collect_seconds: int = 300
    db_path: str = "options_lab.db"
    model_path: str = "artifacts/options_model.pt"
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 5055
    paper_trading: bool = field(
        default_factory=lambda: _bool("LOCAL_PAPER_TRADING", True)
    )
    ollama_url: str = field(
        default_factory=lambda: os.getenv(
            "OLLAMA_URL", "http://127.0.0.1:11434/api/chat"
        )
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
    )

    @property
    def watchlist(self) -> tuple[str, ...]:
        return self.stock_watchlist

    @property
    def configured(self) -> bool:
        return True

    @property
    def paper_execution(self) -> bool:
        return self.paper_trading


CONFIG = Config()
