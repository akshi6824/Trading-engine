from __future__ import annotations

from decimal import Decimal

from Backend.models import Order, Trade, AuctionResult


def run_auction(orders: list[Order]) -> AuctionResult:
    """
    Run a batch double auction.

    Rules:
    - Each participant can submit only one order.
    - Each order is for one unit.
    - Highest bids are matched with lowest asks.
    - A trade occurs only if bid >= ask.
    - Each participant can trade at most once.
    - All matched trades receive the same midpoint clearing price.
    """

    # Validate that every participant has submitted only one order.
    participant_ids = [order.participant_id for order in orders]

    if len(participant_ids) != len(set(participant_ids)):
        raise ValueError("A participant can submit only one order")

    # Separate buyers and sellers.
    buyers = [
        order for order in orders
        if order.side == "BUY"
    ]

    sellers = [
        order for order in orders
        if order.side == "SELL"
    ]

    # Sort buyers by highest bid first.
    buyers.sort(
        key=lambda order: order.price,
        reverse=True
    )

    # Sort sellers by lowest ask first.
    sellers.sort(
        key=lambda order: order.price
    )

    matched_pairs = []

    buyer_index = 0
    seller_index = 0

    # Match buyers and sellers.
    while (
        buyer_index < len(buyers)
        and seller_index < len(sellers)
    ):
        buyer = buyers[buyer_index]
        seller = sellers[seller_index]

        # Stop when the highest remaining bid is below
        # the lowest remaining ask.
        if buyer.price < seller.price:
            break

        matched_pairs.append((buyer, seller))

        buyer_index += 1
        seller_index += 1

    trades = []

    clearing_price = None

    if matched_pairs:
        # Use the marginal matched buyer and seller
        # to calculate the uniform midpoint price.
        marginal_buyer, marginal_seller = matched_pairs[-1]

        clearing_price = (
            marginal_buyer.price + marginal_seller.price
        ) / Decimal("2")

        for buyer, seller in matched_pairs:
            trade = Trade(
                buyer_id=buyer.participant_id,
                seller_id=seller.participant_id,
                bid_price=buyer.price,
                ask_price=seller.price,
                transaction_price=clearing_price
            )

            trades.append(trade)

    # Participants who did not trade.
    traded_buyer_ids = {
        trade.buyer_id for trade in trades
    }

    traded_seller_ids = {
        trade.seller_id for trade in trades
    }

    unmatched_buyers = [
        buyer for buyer in buyers
        if buyer.participant_id not in traded_buyer_ids
    ]

    unmatched_sellers = [
        seller for seller in sellers
        if seller.participant_id not in traded_seller_ids
    ]

    return AuctionResult(
        trades=trades,
        unmatched_buyers=unmatched_buyers,
        unmatched_sellers=unmatched_sellers,
        clearing_price=clearing_price
    )
