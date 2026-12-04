from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

import boto3

from Backend.dynamodb_repository import (
    ActiveAuctionExistsError,
    DuplicateOrderError,
    ExchangeRepository,
    rupees_to_paise,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_DURATION_SECONDS = 300
MIN_DURATION_SECONDS = 10
MAX_DURATION_SECONDS = 850


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj == int(obj) else float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body")
    if not raw_body:
        return {}
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise ValueError("Request body must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object")
    return parsed


def _parse_groups(raw_groups: Any) -> set[str]:
    if isinstance(raw_groups, list):
        return {str(g).strip() for g in raw_groups if str(g).strip()}
    if isinstance(raw_groups, str):
        cleaned = raw_groups.strip().strip("[]")
        return {part.strip() for part in cleaned.replace(",", " ").split() if part.strip()}
    return set()


def _get_auth_context(event: dict[str, Any]) -> tuple[str, str, set[str]]:
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    participant_id = str(claims.get("sub") or "").strip()
    if not participant_id:
        raise PermissionError("Missing authenticated user identity")

    participant_label = str(
        claims.get("email")
        or claims.get("cognito:username")
        or claims.get("username")
        or participant_id
    ).strip()
    groups = _parse_groups(claims.get("cognito:groups"))
    return participant_id, participant_label, groups


def _is_sealed_mode() -> bool:
    return os.environ.get("SEALED_ORDER_BOOK", "true").lower() == "true"


def _paise_to_rupees_number(paise: Optional[int]) -> Optional[float]:
    if paise is None:
        return None
    return round(int(paise) / 100.0, 2)


def _format_order(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "participant_id": item["participant_id"],
        "participant_label": item.get("participant_label", item["participant_id"]),
        "side": item["side"],
        "price_paise": int(item["price_paise"]),
        "price_rupees": _paise_to_rupees_number(int(item["price_paise"])),
        "quantity": int(item.get("quantity", 1)),
        "timestamp": item["timestamp"],
    }


def _format_trade(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "trade_id": item["trade_id"],
        "buyer_id": item["buyer_id"],
        "seller_id": item["seller_id"],
        "buyer_label": item.get("buyer_label", item["buyer_id"]),
        "seller_label": item.get("seller_label", item["seller_id"]),
        "bid_price_rupees": _paise_to_rupees_number(int(item["bid_price_paise"])),
        "ask_price_rupees": _paise_to_rupees_number(int(item["ask_price_paise"])),
        "transaction_price_rupees": _paise_to_rupees_number(int(item["transaction_price_paise"])),
        "quantity": int(item.get("quantity", 1)),
    }


def _get_repo(repo: Optional[ExchangeRepository]) -> ExchangeRepository:
    return repo or ExchangeRepository(os.environ["TABLE_NAME"])


def _get_sqs(sqs_client: Any) -> Any:
    return sqs_client or boto3.client("sqs")


def _handle_get_current(
    event: dict[str, Any],
    repo: ExchangeRepository,
) -> dict[str, Any]:
    participant_id, _, groups = _get_auth_context(event)
    organizer_group = os.environ.get("ORGANIZER_GROUP", "Organizers")
    auction = repo.get_current_auction()
    now = _utc_now()

    if not auction:
        return _response(200, {
            "auction": None,
            "server_now": now.isoformat(),
            "is_organizer": organizer_group in groups,
            "my_order": None,
        })

    end_dt = datetime.fromisoformat(auction["end_time"])
    seconds_remaining = max(0, int((end_dt - now).total_seconds()))
    my_order = repo.get_order(auction["auction_id"], participant_id)

    return _response(200, {
        "auction": {
            "auction_id": auction["auction_id"],
            "status": auction["status"],
            "start_time": auction["start_time"],
            "end_time": auction["end_time"],
            "duration_seconds": int(auction.get("duration_seconds", DEFAULT_DURATION_SECONDS)),
            "order_count": int(auction.get("order_count", 0)),
            "trade_count": int(auction.get("trade_count", 0)),
            "clearing_price_rupees": _paise_to_rupees_number(auction.get("clearing_price_paise")),
            "seconds_remaining": seconds_remaining if auction["status"] == "OPEN" else 0,
        },
        "server_now": now.isoformat(),
        "is_organizer": organizer_group in groups,
        "my_order": _format_order(my_order) if my_order else None,
    })


def _handle_start_auction(
    event: dict[str, Any],
    repo: ExchangeRepository,
    sqs: Any,
    request_id: str,
) -> dict[str, Any]:
    participant_id, participant_label, groups = _get_auth_context(event)
    organizer_group = os.environ.get("ORGANIZER_GROUP", "Organizers")
    if organizer_group not in groups:
        return _response(403, {"error": "Only organizers can start an auction round"})

    body = _parse_body(event)
    raw_duration = body.get("duration_seconds", DEFAULT_DURATION_SECONDS)
    if isinstance(raw_duration, bool) or not isinstance(raw_duration, int):
        return _response(400, {"error": "duration_seconds must be an integer"})
    if not (MIN_DURATION_SECONDS <= raw_duration <= MAX_DURATION_SECONDS):
        return _response(
            400,
            {"error": f"duration_seconds must be between {MIN_DURATION_SECONDS} and {MAX_DURATION_SECONDS}"},
        )

    now = _utc_now()
    end_dt = now + timedelta(seconds=raw_duration)
    auction_id = f"A{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    try:
        meta = repo.create_auction(
            auction_id=auction_id,
            start_time=now.isoformat(),
            end_time=end_dt.isoformat(),
            duration_seconds=raw_duration,
            created_by=participant_label or participant_id,
            now_iso=now.isoformat(),
        )
    except ActiveAuctionExistsError as exc:
        return _response(409, {"error": str(exc)})

    sqs.send_message(
        QueueUrl=os.environ["QUEUE_URL"],
        MessageBody=json.dumps({"auction_id": auction_id}),
        DelaySeconds=raw_duration,
    )

    logger.info(json.dumps({
        "event": "auction_started",
        "auction_id": auction_id,
        "duration_seconds": raw_duration,
        "request_id": request_id,
    }))
    return _response(201, {
        "auction_id": meta["auction_id"],
        "status": meta["status"],
        "start_time": meta["start_time"],
        "end_time": meta["end_time"],
        "duration_seconds": raw_duration,
    })


def _handle_submit_order(
    event: dict[str, Any],
    repo: ExchangeRepository,
    request_id: str,
) -> dict[str, Any]:
    participant_id, participant_label, _ = _get_auth_context(event)
    body = _parse_body(event)

    raw_side = str(body.get("side") or "").strip().upper()
    if raw_side not in ("BUY", "SELL"):
        return _response(400, {"error": "side must be BUY or SELL"})

    raw_price = body.get("price_rupees", body.get("price"))
    try:
        price_paise = rupees_to_paise(raw_price)
    except ValueError as exc:
        return _response(400, {"error": str(exc)})

    requested_auction_id = body.get("auction_id")
    auction = (
        repo.get_auction(str(requested_auction_id))
        if requested_auction_id
        else repo.get_current_auction()
    )
    if not auction:
        return _response(404, {"error": "No active auction found"})

    now_iso = _utc_now().isoformat()
    if auction.get("status") != "OPEN" or now_iso >= auction.get("end_time", ""):
        return _response(403, {"error": "Auction is closed; no further orders accepted"})

    try:
        item = repo.submit_order(
            auction_id=auction["auction_id"],
            participant_id=participant_id,
            participant_label=participant_label,
            side=raw_side,
            price_paise=price_paise,
            timestamp=now_iso,
        )
    except DuplicateOrderError as exc:
        return _response(409, {"error": str(exc)})

    logger.info(json.dumps({
        "event": "order_submitted",
        "auction_id": auction["auction_id"],
        "side": raw_side,
        "request_id": request_id,
    }))
    return _response(201, {"order": _format_order(item)})


def _handle_get_order_book(event: dict[str, Any], repo: ExchangeRepository) -> dict[str, Any]:
    participant_id, _, _ = _get_auth_context(event)
    query_params = event.get("queryStringParameters") or {}
    auction_id = query_params.get("auction_id")
    auction = repo.get_auction(auction_id) if auction_id else repo.get_current_auction()

    if not auction:
        return _response(404, {"error": "No auction found"})

    orders = repo.list_orders(auction["auction_id"])
    buy_orders = [o for o in orders if o["side"] == "BUY"]
    sell_orders = [o for o in orders if o["side"] == "SELL"]
    sealed = _is_sealed_mode() and auction["status"] != "COMPLETED"

    if sealed:
        my_order = next((o for o in orders if o["participant_id"] == participant_id), None)
        return _response(200, {
            "auction_id": auction["auction_id"],
            "status": auction["status"],
            "sealed": True,
            "buy_count": len(buy_orders),
            "sell_count": len(sell_orders),
            "total_orders": len(orders),
            "buy_orders": [],
            "sell_orders": [],
            "my_order": _format_order(my_order) if my_order else None,
        })

    buy_orders.sort(key=lambda o: (-int(o["price_paise"]), o["timestamp"], o["participant_id"]))
    sell_orders.sort(key=lambda o: (int(o["price_paise"]), o["timestamp"], o["participant_id"]))

    return _response(200, {
        "auction_id": auction["auction_id"],
        "status": auction["status"],
        "sealed": False,
        "buy_count": len(buy_orders),
        "sell_count": len(sell_orders),
        "total_orders": len(orders),
        "buy_orders": [_format_order(o) for o in buy_orders],
        "sell_orders": [_format_order(o) for o in sell_orders],
    })


def _handle_get_results(event: dict[str, Any], repo: ExchangeRepository) -> dict[str, Any]:
    _get_auth_context(event)
    query_params = event.get("queryStringParameters") or {}
    auction_id = query_params.get("auction_id")
    auction = repo.get_auction(auction_id) if auction_id else repo.get_current_auction()

    if not auction:
        return _response(404, {"error": "No auction found"})

    if auction["status"] != "COMPLETED":
        return _response(200, {
            "auction_id": auction["auction_id"],
            "status": auction["status"],
            "clearing_price_rupees": None,
            "trade_count": 0,
            "trades": [],
            "unmatched_buyers": [],
            "unmatched_sellers": [],
        })

    trades = repo.list_trades(auction["auction_id"])
    return _response(200, {
        "auction_id": auction["auction_id"],
        "status": auction["status"],
        "clearing_price_rupees": _paise_to_rupees_number(auction.get("clearing_price_paise")),
        "trade_count": int(auction.get("trade_count", len(trades))),
        "trades": [_format_trade(t) for t in trades],
        "unmatched_buyers": [
            {
                "participant_id": u["participant_id"],
                "participant_label": u.get("participant_label", u["participant_id"]),
                "price_rupees": _paise_to_rupees_number(int(u["price_paise"])),
            }
            for u in auction.get("unmatched_buyers", [])
        ],
        "unmatched_sellers": [
            {
                "participant_id": u["participant_id"],
                "participant_label": u.get("participant_label", u["participant_id"]),
                "price_rupees": _paise_to_rupees_number(int(u["price_paise"])),
            }
            for u in auction.get("unmatched_sellers", [])
        ],
    })


def _handle_get_history(event: dict[str, Any], repo: ExchangeRepository) -> dict[str, Any]:
    _get_auth_context(event)
    items = repo.list_history()
    return _response(200, {
        "auctions": [
            {
                "auction_id": item["auction_id"],
                "status": item["status"],
                "start_time": item["start_time"],
                "end_time": item["end_time"],
                "trade_count": int(item.get("trade_count", 0)),
                "clearing_price_rupees": _paise_to_rupees_number(item.get("clearing_price_paise")),
            }
            for item in items
        ]
    })


def _dispatch(
    event: dict[str, Any],
    context: Any,
    repo: Optional[ExchangeRepository] = None,
    sqs_client: Any = None,
) -> dict[str, Any]:
    request_id = getattr(context, "aws_request_id", "local")
    method = event.get("requestContext", {}).get("http", {}).get("method", "").upper()
    path = event.get("rawPath", "")

    try:
        repository = _get_repo(repo)
        if method == "GET" and path.endswith("/auction/current"):
            return _handle_get_current(event, repository)
        if method == "POST" and path.endswith("/auction/start"):
            return _handle_start_auction(event, repository, _get_sqs(sqs_client), request_id)
        if method == "POST" and path.endswith("/auction/submit-order"):
            return _handle_submit_order(event, repository, request_id)
        if method == "GET" and path.endswith("/auction/order-book"):
            return _handle_get_order_book(event, repository)
        if method == "GET" and path.endswith("/auction/results"):
            return _handle_get_results(event, repository)
        if method == "GET" and path.endswith("/auction/history"):
            return _handle_get_history(event, repository)
        return _response(404, {"error": f"Route not found: {method} {path}"})
    except PermissionError as exc:
        return _response(401, {"error": str(exc)})
    except ValueError as exc:
        return _response(400, {"error": str(exc)})
    except Exception:
        logger.exception(json.dumps({"event": "unhandled_api_error", "request_id": request_id}))
        return _response(500, {"error": "Internal server error"})


def auction_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Lambda entrypoint for /auction/current and /auction/start."""
    return _dispatch(event, context)


def order_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Lambda entrypoint for /auction/submit-order."""
    return _dispatch(event, context)


def read_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Lambda entrypoint for /auction/order-book, /auction/results, and /auction/history."""
    return _dispatch(event, context)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Unified Lambda entrypoint for all HTTP API routes."""
    return _dispatch(event, context)

