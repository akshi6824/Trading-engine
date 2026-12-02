
import unittest
from decimal import Decimal

from Backend.models import Order
from Backend.auction import run_auction


class TestDoubleAuction(unittest.TestCase):

    def test_successful_matching(self):
        orders = [
            Order("B1", "BUY", Decimal("50")),
            Order("B2", "BUY", Decimal("40")),
            Order("S1", "SELL", Decimal("20")),
            Order("S2", "SELL", Decimal("35")),
        ]

        result = run_auction(orders)

        self.assertEqual(len(result.trades), 2)
        self.assertEqual(
            result.clearing_price,
            Decimal("37.5")
        )

    def test_no_trade_when_bid_below_ask(self):
        orders = [
            Order("B1", "BUY", Decimal("20")),
            Order("S1", "SELL", Decimal("30")),
        ]

        result = run_auction(orders)

        self.assertEqual(len(result.trades), 0)
        self.assertIsNone(result.clearing_price)

    def test_equal_bid_and_ask(self):
        orders = [
            Order("B1", "BUY", Decimal("30")),
            Order("S1", "SELL", Decimal("30")),
        ]

        result = run_auction(orders)

        self.assertEqual(len(result.trades), 1)
        self.assertEqual(
            result.trades[0].transaction_price,
            Decimal("30")
        )

    def test_participant_cannot_submit_twice(self):
        orders = [
            Order("B1", "BUY", Decimal("50")),
            Order("B1", "SELL", Decimal("20")),
        ]

        with self.assertRaises(ValueError):
            run_auction(orders)

    def test_each_participant_trades_once(self):
        orders = [
            Order("B1", "BUY", Decimal("50")),
            Order("B2", "BUY", Decimal("45")),
            Order("S1", "SELL", Decimal("20")),
            Order("S2", "SELL", Decimal("25")),
        ]

        result = run_auction(orders)

        buyer_ids = [
            trade.buyer_id for trade in result.trades
        ]

        seller_ids = [
            trade.seller_id for trade in result.trades
        ]

        self.assertEqual(len(buyer_ids), len(set(buyer_ids)))
        self.assertEqual(len(seller_ids), len(set(seller_ids)))


if __name__ == "__main__":
    unittest.main()
