from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

from hyperliquid.utils import constants

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def _csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if not raw:
        return default
    return tuple(part.strip().upper() for part in raw.split(",") if part.strip())


@dataclass
class Config:
    """Hyperliquid futures collector + execution configuration."""

    hyperliquid_use_testnet: bool = field(
        default_factory=lambda: _bool("HYPERLIQUID_USE_TESTNET", True)
    )
    hyperliquid_account_address: str = field(
        default_factory=lambda: os.getenv("HYPERLIQUID_ACCOUNT_ADDRESS", "").strip().lower()
    )
    hyperliquid_secret_key: str = field(
        default_factory=lambda: os.getenv("HYPERLIQUID_SECRET_KEY", "").strip()
    )
    hyperliquid_live_trading: bool = field(
        default_factory=lambda: _bool("HYPERLIQUID_LIVE_TRADING", False)
    )
    strategy: str = field(
        default_factory=lambda: os.getenv("HYPERLIQUID_STRATEGY", "baseline")
    )
    perp_watchlist: tuple[str, ...] = field(
        default_factory=lambda: _csv("HYPERLIQUID_PERP_WATCHLIST", ("BTC", "ETH", "SOL"))
    )
    min_daily_change_pct: float = float(os.getenv("MIN_DAILY_CHANGE_PCT", "0.004"))
    max_abs_funding_rate: float = float(os.getenv("MAX_ABS_FUNDING_RATE", "0.0015"))
    min_open_interest: float = float(os.getenv("MIN_OPEN_INTEREST", "1000000"))
    min_day_notional_volume: float = float(os.getenv("MIN_DAY_NOTIONAL_VOLUME", "50000000"))
    max_spread_pct: float = float(os.getenv("MAX_SPREAD_PCT", "0.0015"))
    trade_size_usd: float = float(os.getenv("TRADE_SIZE_USD", "150"))
    max_position_notional_usd: float = float(os.getenv("MAX_POSITION_NOTIONAL_USD", "500"))
    default_leverage: int = int(os.getenv("DEFAULT_LEVERAGE", "3"))
    max_leverage: int = int(os.getenv("MAX_LEVERAGE", "5"))
    max_open_positions: int = int(os.getenv("MAX_OPEN_POSITIONS", "1"))
    max_orders_per_scan: int = int(os.getenv("MAX_ORDERS_PER_SCAN", "1"))
    max_total_notional_usd: float = float(os.getenv("MAX_TOTAL_NOTIONAL_USD", "1500"))
    max_daily_loss: float = float(os.getenv("MAX_DAILY_LOSS", "150"))
    stop_loss_pct: float = float(os.getenv("STOP_LOSS_PCT", "0.02"))
    min_signal_score: float = float(os.getenv("MIN_SIGNAL_SCORE", "0.65"))
    slippage_pct: float = float(os.getenv("ORDER_SLIPPAGE_PCT", "0.01"))
    collect_seconds: int = int(os.getenv("COLLECT_SECONDS", "30"))
    db_path: str = os.getenv("DB_PATH", "hyperliquid_futures.db")
    model_path: str = os.getenv("MODEL_PATH", "artifacts/hyperliquid_model.pt")
    halt_file: str = os.getenv("HALT_FILE", "HALT")
    dashboard_host: str = os.getenv("DASHBOARD_HOST", "127.0.0.1")
    dashboard_port: int = int(os.getenv("DASHBOARD_PORT", "5055"))
    ollama_url: str = field(
        default_factory=lambda: os.getenv(
            "OLLAMA_URL", "http://127.0.0.1:11434/api/chat"
        )
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
    )

    @property
    def hyperliquid_base_url(self) -> str:
        return (
            constants.TESTNET_API_URL
            if self.hyperliquid_use_testnet
            else constants.MAINNET_API_URL
        )

    @property
    def configured(self) -> bool:
        return bool(self.hyperliquid_account_address and self.hyperliquid_secret_key)

    @property
    def execution_enabled(self) -> bool:
        return self.configured and self.hyperliquid_live_trading


CONFIG = Config()
