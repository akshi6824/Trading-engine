from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from Backend.auction import run_auction
from Backend.dynamodb_repository import (
    ExchangeRepository,
    decimal_to_paise,
    paise_to_decimal,
)
from Backend.models import Order

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_repo() -> ExchangeRepository:
    return ExchangeRepository(os.environ["TABLE_NAME"])


def _build_trade_items(
    auction_id: str,
    trades: list[Any],
    labels_by_id: dict[str, str],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for idx, trade in enumerate(trades, start=1):
        trade_id = f"T{idx:04d}"
        items.append(
            {
                "PK": f"AUCTION#{auction_id}",
                "SK": f"TRADE#{idx:04d}",
                "entity_type": "TRADE",
                "trade_id": trade_id,
                "auction_id": auction_id,
                "buyer_id": trade.buyer_id,
                "seller_id": trade.seller_id,
                "buyer_label": labels_by_id.get(trade.buyer_id, trade.buyer_id),
                "seller_label": labels_by_id.get(trade.seller_id, trade.seller_id),
                "bid_price_paise": decimal_to_paise(trade.bid_price),
                "ask_price_paise": decimal_to_paise(trade.ask_price),
                "transaction_price_paise": decimal_to_paise(trade.transaction_price),
                "quantity": 1,
            }
        )
    return items


def _serialize_unmatched(
    orders: list[Order],
    labels_by_id: dict[str, str],
) -> list[dict[str, Any]]:
    return [
        {
            "participant_id": order.participant_id,
            "participant_label": labels_by_id.get(order.participant_id, order.participant_id),
            "side": order.side,
            "price_paise": decimal_to_paise(order.price),
        }
        for order in orders
    ]


def finalize_auction(
    auction_id: str,
    repo: Optional[ExchangeRepository] = None,
    request_id: str = "local",
) -> dict[str, Any]:
    """Idempotently finalize an auction round and store deterministic matching results."""
    repository = repo or _get_repo()
    meta = repository.get_auction(auction_id)
    if not meta:
        logger.warning(json.dumps({"event": "auction_missing", "auction_id": auction_id, "request_id": request_id}))
        return {"auction_id": auction_id, "status": "NOT_FOUND"}

    claimed = repository.claim_auction_for_processing(auction_id)
    if not claimed:
        logger.info(json.dumps({
            "event": "finalization_skipped_already_processed",
            "auction_id": auction_id,
            "status": meta.get("status"),
            "request_id": request_id,
        }))
        return {"auction_id": auction_id, "status": "SKIPPED"}

    raw_orders = repository.list_orders(auction_id)
    # Sort chronologically first so Python's stable sort in run_auction breaks equal-price ties by server timestamp.
    raw_orders.sort(key=lambda item: (item.get("timestamp", ""), item["participant_id"]))

    labels_by_id = {
        item["participant_id"]: item.get("participant_label", item["participant_id"])
        for item in raw_orders
    }
    orders = [
        Order(
            participant_id=item["participant_id"],
            side=item["side"],
            price=paise_to_decimal(int(item["price_paise"])),
            quantity=int(item.get("quantity", 1)),
        )
        for item in raw_orders
    ]

    result = run_auction(orders)
    clearing_price_paise = (
        decimal_to_paise(result.clearing_price)
        if result.clearing_price is not None
        else None
    )
    trade_items = _build_trade_items(auction_id, result.trades, labels_by_id)
    unmatched_buyers = _serialize_unmatched(result.unmatched_buyers, labels_by_id)
    unmatched_sellers = _serialize_unmatched(result.unmatched_sellers, labels_by_id)

    repository.complete_auction(
        auction_id=auction_id,
        start_time=meta["start_time"],
        clearing_price_paise=clearing_price_paise,
        trades=trade_items,
        unmatched_buyers=unmatched_buyers,
        unmatched_sellers=unmatched_sellers,
        finalized_at=_utc_now_iso(),
    )

    logger.info(json.dumps({
        "event": "auction_finalized",
        "auction_id": auction_id,
        "order_count": len(orders),
        "trade_count": len(trade_items),
        "clearing_price_paise": clearing_price_paise,
        "request_id": request_id,
    }))
    return {
        "auction_id": auction_id,
        "status": "COMPLETED",
        "trade_count": len(trade_items),
        "clearing_price_paise": clearing_price_paise,
    }


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint triggered by SQS delay queue messages."""
    request_id = getattr(context, "aws_request_id", "local")
    processed = []
    for record in event.get("Records", []):
        payload = json.loads(record["body"])
        auction_id = payload["auction_id"]
        processed.append(finalize_auction(auction_id=auction_id, request_id=request_id))
    return {"processed": processed}

