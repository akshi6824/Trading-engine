import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

from botocore.exceptions import ClientError

from Backend import App
from Backend.dynamodb_repository import (
    DuplicateOrderError,
    ExchangeRepository,
    decimal_to_paise,
    paise_to_decimal,
    rupees_to_paise,
)
from Backend.finalize_handler import finalize_auction


class InMemoryExchangeTable:
    """Minimal DynamoDB Table double supporting conditional PutItem, UpdateItem, and Query."""

    def __init__(self):
        self.items = {}

    def get_item(self, Key):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": dict(item)} if item is not None else {}

    def put_item(self, Item, ConditionExpression=None):
        key = (Item["PK"], Item["SK"])
        if ConditionExpression and "attribute_not_exists" in ConditionExpression and key in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Exists"}},
                "PutItem",
            )
        self.items[key] = dict(Item)

    def update_item(
        self,
        Key,
        UpdateExpression,
        ConditionExpression=None,
        ExpressionAttributeNames=None,
        ExpressionAttributeValues=None,
    ):
        key = (Key["PK"], Key["SK"])
        item = self.items.get(key)
        if ConditionExpression == "#status = :open":
            if not item or item.get("status") != ExpressionAttributeValues[":open"]:
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Not OPEN"}},
                    "UpdateItem",
                )
            item["status"] = ExpressionAttributeValues[":processing"]
            item["version"] = item.get("version", 0) + 1
            return

        if "order_count" in UpdateExpression and item is not None:
            item["order_count"] = item.get("order_count", 0) + 1
            return

        if ":completed" in (ExpressionAttributeValues or {}) and item is not None:
            vals = ExpressionAttributeValues
            item["status"] = vals[":completed"]
            item["clearing_price_paise"] = vals[":cp"]
            item["trade_count"] = vals[":tc"]
            if ":ub" in vals:
                item["unmatched_buyers"] = vals[":ub"]
                item["unmatched_sellers"] = vals[":us"]
                item["finalized_at"] = vals[":fa"]

    def batch_writer(self):
        table = self

        class _Batch:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, exc_type, exc, tb):
                return False

            def put_item(self_inner, Item):
                table.items[(Item["PK"], Item["SK"])] = dict(Item)

        return _Batch()

    def query(self, KeyConditionExpression, ExpressionAttributeValues, ScanIndexForward=True, Limit=None):
        pk = ExpressionAttributeValues[":pk"]
        prefix = ExpressionAttributeValues.get(":prefix", "")
        matched = [
            dict(v)
            for (item_pk, item_sk), v in self.items.items()
            if item_pk == pk and item_sk.startswith(prefix)
        ]
        matched.sort(key=lambda x: x["SK"], reverse=not ScanIndexForward)
        if Limit is not None:
            matched = matched[:Limit]
        return {"Items": matched}


def _http_event(method, path, sub="user-1", email="buyer1@example.com", groups=None, body=None):
    claims = {"sub": sub, "email": email}
    if groups is not None:
        claims["cognito:groups"] = groups
    return {
        "rawPath": path,
        "requestContext": {
            "http": {"method": method},
            "authorizer": {"jwt": {"claims": claims}},
        },
        "body": json.dumps(body) if body is not None else None,
    }


class TestCurrencyHelpers(unittest.TestCase):
    def test_rupees_to_paise_and_decimal_conversion(self):
        self.assertEqual(rupees_to_paise("37.50"), 3750)
        self.assertEqual(rupees_to_paise(50), 5000)
        self.assertEqual(paise_to_decimal(3750), Decimal("37.5"))
        self.assertEqual(decimal_to_paise(Decimal("37.5")), 3750)

    def test_rejects_invalid_prices(self):
        for bad in [0, -10, "0", "12.345", "abc", None, True]:
            with self.assertRaises(ValueError):
                rupees_to_paise(bad)


class TestBackendWorkflow(unittest.TestCase):
    def setUp(self):
        os.environ["QUEUE_URL"] = "https://sqs.us-east-1.amazonaws.com/339713098793/ExchangeFinalizeQueue"
        os.environ["ORGANIZER_GROUP"] = "Organizers"
        os.environ["SEALED_ORDER_BOOK"] = "true"
        self.table = InMemoryExchangeTable()
        self.repo = ExchangeRepository("ExchangeData", table_resource=self.table)
        self.sqs = MagicMock()

    def test_non_organizer_cannot_start_auction(self):
        event = _http_event("POST", "/auction/start", sub="b1", groups=[])
        resp = App._dispatch(event, None, repo=self.repo, sqs_client=self.sqs)
        self.assertEqual(resp["statusCode"], 403)
        self.sqs.send_message.assert_not_called()

    def test_full_auction_lifecycle_and_idempotent_finalization(self):
        start_resp = App._dispatch(
            _http_event("POST", "/auction/start", sub="admin-1", email="admin@example.com", groups=["Organizers"]),
            None,
            repo=self.repo,
            sqs_client=self.sqs,
        )
        self.assertEqual(start_resp["statusCode"], 201)
        auction_id = json.loads(start_resp["body"])["auction_id"]
        self.sqs.send_message.assert_called_once()
        self.assertEqual(self.sqs.send_message.call_args.kwargs["DelaySeconds"], 300)

        # Submit valid buyer & seller orders matching Appendix A (50, 40 vs 20, 35 -> clearing 37.50).
        for sub, email, side, price in [
            ("b1", "b1@test.com", "BUY", 50),
            ("b2", "b2@test.com", "BUY", 40),
            ("b3", "b3@test.com", "BUY", 30),
            ("s1", "s1@test.com", "SELL", 20),
            ("s2", "s2@test.com", "SELL", 35),
            ("s3", "s3@test.com", "SELL", 45),
        ]:
            res = App._dispatch(
                _http_event("POST", "/auction/submit-order", sub=sub, email=email, body={"side": side, "price_rupees": price}),
                None,
                repo=self.repo,
            )
            self.assertEqual(res["statusCode"], 201)

        # Duplicate submission is rejected with 409 and does not overwrite.
        dup = App._dispatch(
            _http_event("POST", "/auction/submit-order", sub="b1", email="b1@test.com", body={"side": "SELL", "price_rupees": 10}),
            None,
            repo=self.repo,
        )
        self.assertEqual(dup["statusCode"], 409)

        # Order book stays sealed while OPEN.
        book_open = json.loads(
            App._dispatch(_http_event("GET", "/auction/order-book", sub="b1"), None, repo=self.repo)["body"]
        )
        self.assertTrue(book_open["sealed"])
        self.assertEqual(book_open["total_orders"], 6)
        self.assertEqual(book_open["buy_orders"], [])

        # Finalize via pure matching engine.
        fin_result = finalize_auction(auction_id, repo=self.repo, request_id="req-1")
        self.assertEqual(fin_result["status"], "COMPLETED")
        self.assertEqual(fin_result["trade_count"], 2)
        self.assertEqual(fin_result["clearing_price_paise"], 3750)

        # Repeated SQS delivery is safely skipped without duplicating trades.
        second_fin = finalize_auction(auction_id, repo=self.repo, request_id="req-2")
        self.assertEqual(second_fin["status"], "SKIPPED")

        # Results endpoint returns trades, clearing price, and unmatched orders.
        results = json.loads(
            App._dispatch(_http_event("GET", "/auction/results", sub="b1"), None, repo=self.repo)["body"]
        )
        self.assertEqual(results["status"], "COMPLETED")
        self.assertEqual(results["clearing_price_rupees"], 37.5)
        self.assertEqual(len(results["trades"]), 2)
        self.assertEqual(len(results["unmatched_buyers"]), 1)
        self.assertEqual(len(results["unmatched_sellers"]), 1)

    def test_late_order_after_deadline_rejected(self):
        now = datetime.now(timezone.utc)
        self.repo.create_auction(
            auction_id="A-EXPIRED",
            start_time=(now - timedelta(minutes=6)).isoformat(),
            end_time=(now - timedelta(minutes=1)).isoformat(),
            duration_seconds=300,
            created_by="admin",
            now_iso=now.isoformat(),
        )
        res = App._dispatch(
            _http_event("POST", "/auction/submit-order", sub="b1", body={"side": "BUY", "price_rupees": 25}),
            None,
            repo=self.repo,
        )
        self.assertEqual(res["statusCode"], 403)

    def test_timestamp_tie_breaking_uses_earlier_submission(self):
        now = datetime.now(timezone.utc)
        self.repo.create_auction(
            auction_id="A-TIE",
            start_time=now.isoformat(),
            end_time=(now + timedelta(minutes=5)).isoformat(),
            duration_seconds=300,
            created_by="admin",
            now_iso=now.isoformat(),
        )
        # z-user submits first, a-user submits later at the same price; z-user must win the match.
        self.repo.submit_order("A-TIE", "z-buyer", "z", "BUY", 5000, "2026-12-02T10:00:01+00:00")
        self.repo.submit_order("A-TIE", "a-buyer", "a", "BUY", 5000, "2026-12-02T10:00:05+00:00")
        self.repo.submit_order("A-TIE", "s1", "s1", "SELL", 4000, "2026-12-02T10:00:02+00:00")

        fin = finalize_auction("A-TIE", repo=self.repo)
        self.assertEqual(fin["trade_count"], 1)
        trades = self.repo.list_trades("A-TIE")
        self.assertEqual(trades[0]["buyer_id"], "z-buyer")


if __name__ == "__main__":
    unittest.main()

