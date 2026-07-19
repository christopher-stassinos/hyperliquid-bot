from dataclasses import dataclass


@dataclass
class MarketSnapshot:
    symbol: str
    mark_price: float
    mid_price: float
    oracle_price: float
    prev_day_price: float
    daily_change: float
    funding: float
    premium: float
    open_interest: float
    day_notional_volume: float
    bid: float
    ask: float
    spread_pct: float
    sz_decimals: int
    max_leverage: int


@dataclass
class Signal:
    symbol: str
    action: str
    side: str
    score: float
    reference_price: float
    size: float
    leverage: int
    thesis: str
    strategy: str


@dataclass
class PositionSnapshot:
    symbol: str
    side: str
    size: float
    entry_price: float
    mark_price: float
    position_value: float
    margin_used: float
    unrealized_pnl: float
    leverage_type: str
    leverage_value: float
    status: str = "OPEN"
