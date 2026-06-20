from config import Config
from models import Signal


def approve(cfg: Config, signal: Signal, open_positions: int, day_pnl: float):
    if signal.score < cfg.min_signal_score:
        return False, "score below threshold"
    if signal.premium <= 0 or signal.premium > cfg.max_premium_per_trade:
        return False, "premium outside risk limit"
    if signal.quantity != 1:
        return False, "only one-contract trials are allowed"
    if open_positions >= cfg.max_open_positions:
        return False, "position cap reached"
    if day_pnl <= -cfg.max_daily_loss:
        return False, "daily loss limit reached"
    return True, "approved for local simulation only"

