from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default=False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    trading_base: str = "https://paper-api.alpaca.markets"
    data_base: str = "https://data.alpaca.markets"
    api_key: str = field(default_factory=lambda: os.getenv("ALPACA_API_KEY", ""))
    secret_key: str = field(default_factory=lambda: os.getenv("ALPACA_SECRET_KEY", ""))
    paper_execution: bool = field(
        default_factory=lambda: _bool("ALPACA_PAPER_EXECUTION")
    )
    strategy: str = field(
        default_factory=lambda: os.getenv("OPTIONS_STRATEGY", "baseline")
    )
    watchlist: tuple[str, ...] = ("SPY", "QQQ", "IWM", "AAPL", "NVDA")
    min_dte: int = 7
    max_dte: int = 35
    target_delta: float = 0.35
    max_spread_pct: float = 0.15
    min_open_interest: int = 100
    max_premium_per_trade: float = 150.0
    max_open_positions: int = 4
    max_daily_loss: float = 100.0
    min_signal_score: float = 0.65
    collect_seconds: int = 300
    db_path: str = "options_lab.db"
    model_path: str = "artifacts/options_model.pt"
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 5055
    ollama_url: str = field(
        default_factory=lambda: os.getenv(
            "OLLAMA_URL", "http://127.0.0.1:11434/api/chat"
        )
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
    )

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.secret_key)

    def assert_paper_only(self):
        if self.trading_base.rstrip("/") != "https://paper-api.alpaca.markets":
            raise RuntimeError("Live Alpaca endpoint is forbidden in this project")


CONFIG = Config()
CONFIG.assert_paper_only()
