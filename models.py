from dataclasses import dataclass


@dataclass
class OptionQuote:
    symbol: str
    underlying: str
    option_type: str
    strike: float
    expiration: str
    bid: float
    ask: float
    delta: float
    gamma: float
    theta: float
    vega: float
    iv: float
    open_interest: int

    @property
    def midpoint(self) -> float:
        return (self.bid + self.ask) / 2 if self.bid and self.ask else 0.0

    @property
    def spread_pct(self) -> float:
        return (self.ask - self.bid) / self.midpoint if self.midpoint else 1.0


@dataclass
class Signal:
    underlying: str
    option_symbol: str
    action: str
    score: float
    premium: float
    quantity: int
    thesis: str
    strategy: str

