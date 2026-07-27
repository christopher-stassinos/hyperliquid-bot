"""Hyperliquid tick and lot size helpers."""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

MAX_PERP_DECIMALS = 6
MAX_SIG_FIGS = 5


def floor_size(size: float, sz_decimals: int) -> float:
    """Floor a size to szDecimals places."""
    if size <= 0:
        return 0.0
    quantum = Decimal(1).scaleb(-int(sz_decimals))
    return float(Decimal(repr(size)).quantize(quantum, rounding=ROUND_DOWN))


def price_decimals(sz_decimals: int) -> int:
    return max(MAX_PERP_DECIMALS - int(sz_decimals), 0)


def round_price(price: float, sz_decimals: int) -> float:
    """Round a perp price to the nearest venue-valid tick."""
    if price <= 0:
        return 0.0
    rounded = round(float(f"{price:.{MAX_SIG_FIGS}g}"), price_decimals(sz_decimals))
    return float(Decimal(repr(rounded)).normalize())


def is_valid_price(price: float, sz_decimals: int) -> bool:
    if price <= 0:
        return False
    value = Decimal(repr(price)).normalize()
    if value == value.to_integral_value():
        return True
    if len(value.as_tuple().digits) > MAX_SIG_FIGS:
        return False
    return -value.as_tuple().exponent <= price_decimals(sz_decimals)


def valid_price_increment(price: float, sz_decimals: int) -> float:
    """Smallest increment that can change a valid price at this magnitude."""
    integer_digits = max(len(str(int(abs(price)))), 1)
    significant_tick = 10.0 ** max(integer_digits - MAX_SIG_FIGS, 0)
    decimal_tick = float(Decimal(1).scaleb(-price_decimals(sz_decimals)))
    return max(significant_tick, decimal_tick)


def floor_price(price: float, sz_decimals: int) -> float:
    """Quantize down so a maker bid never becomes more aggressive."""
    result = round_price(price, sz_decimals)
    step = valid_price_increment(price, sz_decimals)
    while result > price:
        result = round_price(result - step, sz_decimals)
    if not is_valid_price(result, sz_decimals):
        raise ValueError("cannot floor price to a valid Hyperliquid tick")
    return result


def ceil_price(price: float, sz_decimals: int) -> float:
    """Quantize up so a maker ask never becomes more aggressive."""
    result = round_price(price, sz_decimals)
    step = valid_price_increment(price, sz_decimals)
    while result < price:
        result = round_price(result + step, sz_decimals)
    if not is_valid_price(result, sz_decimals):
        raise ValueError("cannot ceil price to a valid Hyperliquid tick")
    return result


def tick(sz_decimals: int) -> float:
    return float(Decimal(1).scaleb(-price_decimals(sz_decimals)))


def round_stop_price(
    price: float, sz_decimals: int, position_side: str, reference_price: float
) -> float:
    """Round a stop to a valid tick while keeping it beyond the entry."""
    result = round_price(price, sz_decimals)
    step = tick(sz_decimals)
    is_long = position_side.upper() == "LONG"
    guard = 0
    while guard < 8 and (
        (is_long and result >= reference_price)
        or (not is_long and result <= reference_price)
    ):
        result = round_price(result - step if is_long else result + step, sz_decimals)
        guard += 1
    if result <= 0 or not is_valid_price(result, sz_decimals):
        raise ValueError(
            f"cannot derive a valid stop tick from {price} (szDecimals={sz_decimals})"
        )
    return result
