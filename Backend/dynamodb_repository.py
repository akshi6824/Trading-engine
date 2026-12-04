from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

import boto3
from botocore.exceptions import ClientError

CURRENT_AUCTION_PK = "SYSTEM"
CURRENT_AUCTION_SK = "CURRENT_AUCTION"
HISTORY_PK = "HISTORY"


class DuplicateOrderError(Exception):
    """Raised when a participant attempts to submit more than one order."""


class ActiveAuctionExistsError(Exception):
    """Raised when an organizer starts a round while another round is open."""


def rupees_to_paise(raw_price: Any) -> int:
    """Convert a positive rupee value (with <= 2 decimal places) to integer paise."""
    if isinstance(raw_price, bool) or raw_price is None:
        raise ValueError("Price must be a valid positive number")

    try:
        amount = Decimal(str(raw_price).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Price must be a valid number") from exc

    if not amount.is_finite() or amount <= Decimal("0"):
        raise ValueError("Price must be greater than 0")

    scaled = amount * Decimal("100")
    if scaled != scaled.to_integral_value():
        raise ValueError("Price can have at most two decimal places")

    return int(scaled)


def paise_to_decimal(paise: int) -> Decimal:
    """Convert integer paise to a Decimal rupee amount."""
    return Decimal(int(paise)) / Decimal("100")


def decimal_to_paise(amount: Decimal) -> int:
    """Convert a Decimal rupee amount (such as midpoint price) to integer paise."""
    scaled = (amount * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP)
    return int(scaled)


def _is_conditional_failure(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


class ExchangeRepository:
    """DynamoDB single-table repository for auctions, orders, trades, and history."""

    def __init__(self, table_name: str, table_resource: Any = None):
        if table_resource is not None:
            self._table = table_resource
        else:
            self._table = boto3.resource("dynamodb").Table(table_name)

    def get_auction(self, auction_id: str) -> Optional[dict[str, Any]]:
        """Fetch auction META record by auction_id."""
        resp = self._table.get_item(
            Key={"PK": f"AUCTION#{auction_id}", "SK": "META"}
        )
        return resp.get("Item")

    def get_current_auction(self) -> Optional[dict[str, Any]]:
        """Fetch the active or most recently created auction META record."""
        pointer = self._table.get_item(
            Key={"PK": CURRENT_AUCTION_PK, "SK": CURRENT_AUCTION_SK}
        ).get("Item")
        if not pointer:
            return None
        return self.get_auction(pointer["auction_id"])

    def create_auction(
        self,
        auction_id: str,
        start_time: str,
        end_time: str,
        duration_seconds: int,
        created_by: str,
        now_iso: str,
    ) -> dict[str, Any]:
        """Create a new OPEN auction round unless an unexpired round is still OPEN."""
        current = self.get_current_auction()
        if current and current.get("status") == "OPEN" and now_iso < current.get("end_time", ""):
            raise ActiveAuctionExistsError("An auction round is already open")

        meta_item = {
            "PK": f"AUCTION#{auction_id}",
            "SK": "META",
            "entity_type": "AUCTION",
            "auction_id": auction_id,
            "status": "OPEN",
            "start_time": start_time,
            "end_time": end_time,
            "duration_seconds": int(duration_seconds),
            "created_by": created_by,
            "clearing_price_paise": None,
            "trade_count": 0,
            "order_count": 0,
            "unmatched_buyers": [],
            "unmatched_sellers": [],
            "version": 1,
        }

        try:
            self._table.put_item(
                Item=meta_item,
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                raise ActiveAuctionExistsError("Auction ID already exists") from exc
            raise

        self._table.put_item(
            Item={
                "PK": CURRENT_AUCTION_PK,
                "SK": CURRENT_AUCTION_SK,
                "auction_id": auction_id,
                "updated_at": start_time,
            }
        )
        self._table.put_item(
            Item={
                "PK": HISTORY_PK,
                "SK": f"{start_time}#{auction_id}",
                "auction_id": auction_id,
                "status": "OPEN",
                "start_time": start_time,
                "end_time": end_time,
                "clearing_price_paise": None,
                "trade_count": 0,
            }
        )
        return meta_item

    def submit_order(
        self,
        auction_id: str,
        participant_id: str,
        participant_label: str,
        side: str,
        price_paise: int,
        timestamp: str,
    ) -> dict[str, Any]:
        """Insert an immutable one-unit order; fails with DuplicateOrderError if already exists."""
        order_item = {
            "PK": f"AUCTION#{auction_id}",
            "SK": f"ORDER#{participant_id}",
            "entity_type": "ORDER",
            "auction_id": auction_id,
            "participant_id": participant_id,
            "participant_label": participant_label,
            "side": side,
            "price_paise": int(price_paise),
            "quantity": 1,
            "timestamp": timestamp,
        }

        try:
            self._table.put_item(
                Item=order_item,
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                raise DuplicateOrderError("Participant has already submitted an order") from exc
            raise

        self._table.update_item(
            Key={"PK": f"AUCTION#{auction_id}", "SK": "META"},
            UpdateExpression="SET order_count = if_not_exists(order_count, :zero) + :one",
            ExpressionAttributeValues={":zero": 0, ":one": 1},
        )
        return order_item

    def get_order(self, auction_id: str, participant_id: str) -> Optional[dict[str, Any]]:
        """Fetch a single participant's order for the specified auction."""
        resp = self._table.get_item(
            Key={"PK": f"AUCTION#{auction_id}", "SK": f"ORDER#{participant_id}"}
        )
        return resp.get("Item")

    def _query_by_sk_prefix(self, pk: str, prefix: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {":pk": pk, ":prefix": prefix},
        }
        while True:
            resp = self._table.query(**kwargs)
            items.extend(resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key
        return items

    def list_orders(self, auction_id: str) -> list[dict[str, Any]]:
        """List all ORDER# items for an auction."""
        return self._query_by_sk_prefix(f"AUCTION#{auction_id}", "ORDER#")

    def list_trades(self, auction_id: str) -> list[dict[str, Any]]:
        """List all TRADE# items for an auction."""
        return self._query_by_sk_prefix(f"AUCTION#{auction_id}", "TRADE#")

    def list_history(self, limit: int = 20) -> list[dict[str, Any]]:
        """List recent auction rounds in reverse chronological order."""
        resp = self._table.query(
            KeyConditionExpression="PK = :pk",
            ExpressionAttributeValues={":pk": HISTORY_PK},
            ScanIndexForward=False,
            Limit=limit,
        )
        return resp.get("Items", [])

    def claim_auction_for_processing(self, auction_id: str) -> bool:
        """Atomically transition auction status from OPEN to PROCESSING."""
        try:
            self._table.update_item(
                Key={"PK": f"AUCTION#{auction_id}", "SK": "META"},
                UpdateExpression="SET #status = :processing, version = if_not_exists(version, :zero) + :one",
                ConditionExpression="#status = :open",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={
                    ":open": "OPEN",
                    ":processing": "PROCESSING",
                    ":zero": 0,
                    ":one": 1,
                },
            )
            return True
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise

    def complete_auction(
        self,
        auction_id: str,
        start_time: str,
        clearing_price_paise: Optional[int],
        trades: list[dict[str, Any]],
        unmatched_buyers: list[dict[str, Any]],
        unmatched_sellers: list[dict[str, Any]],
        finalized_at: str,
    ) -> None:
        """Persist deterministic TRADE# records and mark the auction COMPLETED."""
        if trades:
            with self._table.batch_writer() as batch:
                for trade in trades:
                    batch.put_item(Item=trade)

        self._table.update_item(
            Key={"PK": f"AUCTION#{auction_id}", "SK": "META"},
            UpdateExpression=(
                "SET #status = :completed, "
                "clearing_price_paise = :cp, "
                "trade_count = :tc, "
                "unmatched_buyers = :ub, "
                "unmatched_sellers = :us, "
                "finalized_at = :fa, "
                "version = if_not_exists(version, :zero) + :one"
            ),
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":completed": "COMPLETED",
                ":cp": clearing_price_paise,
                ":tc": len(trades),
                ":ub": unmatched_buyers,
                ":us": unmatched_sellers,
                ":fa": finalized_at,
                ":zero": 0,
                ":one": 1,
            },
        )

        self._table.update_item(
            Key={"PK": HISTORY_PK, "SK": f"{start_time}#{auction_id}"},
            UpdateExpression="SET #status = :completed, clearing_price_paise = :cp, trade_count = :tc",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":completed": "COMPLETED",
                ":cp": clearing_price_paise,
                ":tc": len(trades),
            },
        )

