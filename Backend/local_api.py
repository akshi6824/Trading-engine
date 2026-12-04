from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

from Backend.auction import run_auction
from Backend.models import Order

STATE = {"auction": None, "history": []}
LOCK = threading.RLock()


def now():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.isoformat()


def response(status, data):
    return status, data


def parse_user(handler):
    auth = handler.headers.get("Authorization", "")
    if not auth.startswith("Bearer demo:"):
        raise PermissionError("Please sign in using a local demo account")
    parts = auth[len("Bearer "):].split(":")
    if len(parts) < 3:
        raise PermissionError("Invalid demo session")
    return {"sub": parts[1], "email": parts[1], "role": parts[2]}


def finalize_if_due(auction):
    if auction and auction["status"] == "OPEN" and now() >= auction["end_dt"]:
        orders = auction["orders"]
        model_orders = [
            Order(participant_id=o["participant_id"], side=o["side"],
                  price=Decimal(str(o["price_rupees"])), quantity=1)
            for o in orders
        ]
        result = run_auction(model_orders)
        trades = []
        for i, trade in enumerate(result.trades, 1):
            buyer = next(o for o in orders if o["participant_id"] == trade.buyer_id)
            seller = next(o for o in orders if o["participant_id"] == trade.seller_id)
            trades.append({
                "trade_id": f"T{i}",
                "buyer_id": trade.buyer_id,
                "seller_id": trade.seller_id,
                "buyer_label": buyer["participant_label"],
                "seller_label": seller["participant_label"],
                "bid_price_rupees": float(trade.bid_price),
                "ask_price_rupees": float(trade.ask_price),
                "transaction_price_rupees": float(trade.transaction_price),
                "quantity": 1,
            })
        auction["status"] = "COMPLETED"
        auction["trade_count"] = len(trades)
        auction["clearing_price_rupees"] = (
            float(result.clearing_price) if result.clearing_price is not None else None
        )
        auction["trades"] = trades
        auction["unmatched_buyers"] = [
            {"participant_id": o.participant_id, "participant_label": o.participant_id,
             "price_rupees": float(o.price)}
            for o in result.unmatched_buyers
        ]
        auction["unmatched_sellers"] = [
            {"participant_id": o.participant_id, "participant_label": o.participant_id,
             "price_rupees": float(o.price)}
            for o in result.unmatched_sellers
        ]
        STATE["history"].insert(0, {
            "auction_id": auction["auction_id"], "status": "COMPLETED",
            "start_time": auction["start_time"], "end_time": auction["end_time"],
            "trade_count": auction["trade_count"],
            "clearing_price_rupees": auction["clearing_price_rupees"],
        })


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "http://localhost:5173")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_json(200, {"ok": True})

    def do_GET(self):
        self.route()

    def do_POST(self):
        self.route()

    def route(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            user = parse_user(self)
            with LOCK:
                auction = STATE["auction"]
                finalize_if_due(auction)
                if path == "/auction/current" and self.command == "GET":
                    mine = next((o for o in auction["orders"] if o["participant_id"] == user["sub"]), None) if auction else None
                    public_auction = None
                    if auction:
                        public_auction = {k: auction[k] for k in (
                            "auction_id", "status", "start_time", "end_time",
                            "duration_seconds", "order_count", "trade_count",
                            "clearing_price_rupees"
                        )}
                        public_auction["seconds_remaining"] = max(
                            0, int((auction["end_dt"] - now()).total_seconds())
                        ) if auction["status"] == "OPEN" else 0
                    self.send_json(200, {
                        "auction": public_auction, "server_now": iso(now()),
                        "is_organizer": user["role"] == "organizer", "my_order": mine
                    })
                    return

                if path == "/auction/start" and self.command == "POST":
                    if user["role"] != "organizer":
                        self.send_json(403, {"error": "Only organizers can start an auction round"})
                        return
                    if auction and auction["status"] in ("OPEN", "PROCESSING"):
                        self.send_json(409, {"error": "An auction is already active"})
                        return
                    body = self.read_body()
                    duration = body.get("duration_seconds", 300)
                    if isinstance(duration, bool) or not isinstance(duration, int) or not 10 <= duration <= 850:
                        self.send_json(400, {"error": "duration_seconds must be between 10 and 850"})
                        return
                    start = now()
                    end = start + timedelta(seconds=duration)
                    aid = "LOCAL-" + uuid.uuid4().hex[:8].upper()
                    STATE["auction"] = {
                        "auction_id": aid, "status": "OPEN", "start_time": iso(start),
                        "end_time": iso(end), "start_dt": start, "end_dt": end,
                        "duration_seconds": duration, "order_count": 0, "trade_count": 0,
                        "clearing_price_rupees": None, "orders": [], "trades": [],
                        "unmatched_buyers": [], "unmatched_sellers": [],
                    }
                    self.send_json(201, {"auction_id": aid, "status": "OPEN",
                        "start_time": iso(start), "end_time": iso(end), "duration_seconds": duration})
                    return

                if path == "/auction/submit-order" and self.command == "POST":
                    body = self.read_body()
                    if not auction:
                        self.send_json(404, {"error": "No active auction found"})
                        return
                    if auction["status"] != "OPEN" or now() >= auction["end_dt"]:
                        finalize_if_due(auction)
                        self.send_json(403, {"error": "Auction is closed; no further orders accepted"})
                        return
                    if any(o["participant_id"] == user["sub"] for o in auction["orders"]):
                        self.send_json(409, {"error": "A participant can submit only one order"})
                        return
                    side = str(body.get("side", "")).upper()
                    if side not in ("BUY", "SELL"):
                        self.send_json(400, {"error": "side must be BUY or SELL"})
                        return
                    try:
                        price = Decimal(str(body.get("price_rupees", "")))
                        if not price.is_finite() or price <= 0:
                            raise ValueError()
                    except (InvalidOperation, ValueError):
                        self.send_json(400, {"error": "Enter a valid positive price in rupees"})
                        return
                    order = {
                        "participant_id": user["sub"], "participant_label": user["sub"],
                        "side": side, "price_rupees": float(price), "price_paise": int(price * 100),
                        "quantity": 1, "timestamp": iso(now()),
                    }
                    auction["orders"].append(order)
                    auction["order_count"] = len(auction["orders"])
                    self.send_json(201, {"order": order})
                    return

                if path == "/auction/order-book" and self.command == "GET":
                    if not auction:
                        self.send_json(404, {"error": "No auction found"})
                        return
                    sealed = auction["status"] != "COMPLETED"
                    buys = sorted([o for o in auction["orders"] if o["side"] == "BUY"],
                                  key=lambda x: (-x["price_rupees"], x["timestamp"]))
                    sells = sorted([o for o in auction["orders"] if o["side"] == "SELL"],
                                   key=lambda x: (x["price_rupees"], x["timestamp"]))
                    self.send_json(200, {
                        "auction_id": auction["auction_id"], "status": auction["status"],
                        "sealed": sealed, "buy_count": len(buys), "sell_count": len(sells),
                        "total_orders": len(auction["orders"]),
                        "buy_orders": [] if sealed else buys,
                        "sell_orders": [] if sealed else sells,
                        "my_order": next((o for o in auction["orders"] if o["participant_id"] == user["sub"]), None)
                    })
                    return

                if path == "/auction/results" and self.command == "GET":
                    if not auction:
                        self.send_json(404, {"error": "No auction found"})
                        return
                    self.send_json(200, {
                        "auction_id": auction["auction_id"], "status": auction["status"],
                        "clearing_price_rupees": auction["clearing_price_rupees"],
                        "trade_count": auction["trade_count"], "trades": auction["trades"],
                        "unmatched_buyers": auction["unmatched_buyers"],
                        "unmatched_sellers": auction["unmatched_sellers"],
                    })
                    return

                if path == "/auction/history" and self.command == "GET":
                    self.send_json(200, {"auctions": STATE["history"]})
                    return

                self.send_json(404, {"error": "Route not found"})
        except PermissionError as exc:
            self.send_json(401, {"error": str(exc)})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            value = json.loads(raw.decode("utf-8"))
            return value if isinstance(value, dict) else {}
        except json.JSONDecodeError:
            return {}


if __name__ == "__main__":
    print("TRADEX local API running at http://localhost:8000")
    print("Demo organizer: organizer@tradex.test")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
