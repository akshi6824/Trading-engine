
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Optional


@dataclass
class Order:
    participant_id: str
    side: Literal["BUY", "SELL"]
    price: Decimal
    quantity: int = 1

    def __post_init__(self):
        self.participant_id = self.participant_id.strip()
        self.side = self.side.upper()

        if not self.participant_id:
            raise ValueError("Participant ID cannot be empty")

        if self.side not in ("BUY", "SELL"):
            raise ValueError("Side must be BUY or SELL")

        if self.price < Decimal("0"):
            raise ValueError("Price cannot be negative")

        if self.quantity != 1:
            raise ValueError("Each order must be for exactly one unit")


@dataclass
class Trade:
    buyer_id: str
    seller_id: str
    bid_price: Decimal
    ask_price: Decimal
    transaction_price: Decimal


@dataclass
class AuctionResult:
    trades: list[Trade]
    unmatched_buyers: list[Order]
    unmatched_sellers: list[Order]
    clearing_price: Optional[Decimal]
