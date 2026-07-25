from config import Config
from models import Signal


def approve(cfg: Config, signal: Signal, open_positions: int, day_pnl: float, total_notional: float = 0.0):
    if signal.score < cfg.min_signal_score:
        return False, "score below threshold"
    notional = signal.reference_price * signal.size
    if notional <= 0 or notional > cfg.max_position_notional_usd:
        return False, "position notional outside risk limit"
    if notional < cfg.min_order_value_usd:
        return False, "notional below venue minimum order value"
    if signal.leverage < 1 or signal.leverage > cfg.max_leverage:
        return False, "leverage outside configured ceiling"
    if signal.size <= 0:
        return False, "size must be positive"
    if open_positions >= cfg.max_open_positions:
        return False, "position cap reached"
    if total_notional + notional > cfg.max_total_notional_usd:
        return False, "total notional cap reached"
    if day_pnl <= -abs(cfg.max_daily_loss):
        return False, "daily loss limit reached"
    return True, "approved for Hyperliquid execution"
