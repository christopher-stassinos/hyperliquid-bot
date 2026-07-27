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
        default_factory=lambda: os.getenv("HYPERLIQUID_STRATEGY", "market_maker")
    )
    paper_trading: bool = field(
        default_factory=lambda: _bool("PAPER_TRADING", True)
    )
    mm_quote_size_usd: float = float(os.getenv("MM_QUOTE_SIZE_USD", "50"))
    mm_min_spread_bps: float = float(os.getenv("MM_MIN_SPREAD_BPS", "8"))
    mm_inventory_skew_bps: float = float(os.getenv("MM_INVENTORY_SKEW_BPS", "8"))
    mm_max_inventory_usd: float = float(os.getenv("MM_MAX_INVENTORY_USD", "250"))
    mm_maker_fee_rate: float = float(os.getenv("MM_MAKER_FEE_RATE", "0.00015"))
    mm_volatility_multiplier: float = float(os.getenv("MM_VOLATILITY_MULTIPLIER", "1.5"))
    mm_min_edge_bps: float = float(os.getenv("MM_MIN_EDGE_BPS", "4"))
    mm_trend_guard_bps: float = float(os.getenv("MM_TREND_GUARD_BPS", "1"))
    mm_step_seconds: int = int(os.getenv("MM_STEP_SECONDS", "30"))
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
    min_order_value_usd: float = float(os.getenv("MIN_ORDER_VALUE_USD", "10"))
    max_daily_loss: float = float(os.getenv("MAX_DAILY_LOSS", "150"))
    stop_loss_pct: float = float(os.getenv("STOP_LOSS_PCT", "0.02"))
    min_signal_score: float = float(os.getenv("MIN_SIGNAL_SCORE", "0.65"))
    slippage_pct: float = float(os.getenv("ORDER_SLIPPAGE_PCT", "0.002"))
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

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Reject configurations that are unsafe or cannot ever trade."""
        if self.trade_size_usd < self.min_order_value_usd:
            raise ValueError(
                f"TRADE_SIZE_USD ({self.trade_size_usd}) is below the venue minimum "
                f"({self.min_order_value_usd}); every order would be rejected"
            )
        if self.trade_size_usd > self.max_position_notional_usd:
            raise ValueError("TRADE_SIZE_USD exceeds MAX_POSITION_NOTIONAL_USD")
        if self.default_leverage < 1 or self.default_leverage > self.max_leverage:
            raise ValueError("DEFAULT_LEVERAGE outside 1..MAX_LEVERAGE")
        if self.max_open_positions < 1 or self.max_orders_per_scan < 1:
            raise ValueError("MAX_OPEN_POSITIONS and MAX_ORDERS_PER_SCAN must be >= 1")
        if self.max_daily_loss <= 0:
            raise ValueError("MAX_DAILY_LOSS must be a positive loss magnitude")
        if not 0 < self.slippage_pct < 0.05:
            raise ValueError("ORDER_SLIPPAGE_PCT must be in (0, 0.05)")
        if self.stop_loss_pct <= 0:
            raise ValueError("STOP_LOSS_PCT must be positive")
        if self.slippage_pct * 2 >= self.stop_loss_pct:
            raise ValueError(
                f"round-trip slippage ({self.slippage_pct*2:.3%}) meets or exceeds the stop "
                f"distance ({self.stop_loss_pct:.3%}); transaction cost would swamp the stop"
            )
        if self.hyperliquid_live_trading and not self.configured:
            raise ValueError("HYPERLIQUID_LIVE_TRADING is true but no wallet is configured")
        if self.mm_quote_size_usd < self.min_order_value_usd:
            raise ValueError("MM_QUOTE_SIZE_USD is below the venue minimum")
        if self.mm_max_inventory_usd < self.mm_quote_size_usd:
            raise ValueError("MM_MAX_INVENTORY_USD must cover at least one quote")
        if self.mm_min_spread_bps <= 0 or self.mm_inventory_skew_bps < 0:
            raise ValueError("market-maker spread must be positive and skew non-negative")
        if self.mm_maker_fee_rate < 0:
            raise ValueError("paper maker fee must be conservative and non-negative")
        if self.mm_volatility_multiplier < 1 or self.mm_min_edge_bps < 0:
            raise ValueError("volatility multiplier must be >= 1 and minimum edge non-negative")
        if self.mm_trend_guard_bps <= 0:
            raise ValueError("MM_TREND_GUARD_BPS must be positive")
        if self.mm_step_seconds <= 0 or self.mm_step_seconds > 3600:
            raise ValueError("MM_STEP_SECONDS must be in 1..3600")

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
