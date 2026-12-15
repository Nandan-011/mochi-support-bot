"""Mock marketplace backend: an in-memory SQLite database seeded from data.py.

This stands in for the real order, logistics and ticketing services. The
support agent never touches SQL; it only calls the functions in tools.py,
which call this class, exactly as it would call real internal APIs.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, timedelta

from . import data


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


class Store:
    def __init__(self, today: date | None = None) -> None:
        self.today = today or data.DEMO_TODAY
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._seed()

    # ------------------------------------------------------------------ setup
    def _seed(self) -> None:
        c = self._db
        c.executescript(
            """
            CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT, email TEXT UNIQUE, tier TEXT);
            CREATE TABLE products (sku TEXT PRIMARY KEY, name TEXT, category TEXT, price_jpy INTEGER);
            CREATE TABLE orders (id TEXT PRIMARY KEY, customer_id TEXT, placed TEXT, status TEXT, delivered TEXT);
            CREATE TABLE order_items (order_id TEXT, sku TEXT, qty INTEGER);
            CREATE TABLE shipments (order_id TEXT PRIMARY KEY, carrier TEXT, tracking TEXT, eta TEXT, events TEXT);
            CREATE TABLE returns (id TEXT PRIMARY KEY, order_id TEXT, sku TEXT, reason TEXT,
                                  status TEXT, refund_jpy INTEGER, created TEXT);
            CREATE TABLE tickets (id TEXT PRIMARY KEY, session_id TEXT, priority TEXT, reason TEXT,
                                  summary TEXT, customer_email TEXT, created TEXT);
            """
        )
        c.executemany("INSERT INTO customers VALUES (:id,:name,:email,:tier)", data.CUSTOMERS)
        c.executemany("INSERT INTO products VALUES (:sku,:name,:category,:price_jpy)", data.PRODUCTS)
        for o in data.ORDERS:
            c.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                      (o["id"], o["customer_id"], o["placed"], o["status"], o["delivered"]))
            c.executemany("INSERT INTO order_items VALUES (?,?,?)",
                          [(o["id"], sku, qty) for sku, qty in o["items"]])
        for s in data.SHIPMENTS:
            c.execute("INSERT INTO shipments VALUES (?,?,?,?,?)",
                      (s["order_id"], s["carrier"], s["tracking"], s["eta"], json.dumps(s["events"])))
        c.commit()

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _w(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    # -------------------------------------------------------------- customers
    def customer_by_email(self, email: str) -> dict:
        rows = self._q("SELECT * FROM customers WHERE lower(email)=lower(?)", (email.strip(),))
        if not rows:
            raise NotFound(f"No customer account uses the email {email!r}.")
        return dict(rows[0])

    # ----------------------------------------------------------------- orders
    def _order_row(self, order_id: str) -> sqlite3.Row:
        rows = self._q("SELECT * FROM orders WHERE id=?", (order_id.strip().upper(),))
        if not rows:
            raise NotFound(f"Order {order_id} does not exist.")
        return rows[0]

    def _verify(self, order: sqlite3.Row, email: str) -> dict:
        customer = self.customer_by_email(email)
        if customer["id"] != order["customer_id"]:
            # Same message as not-found would leak less, but this is clearer for the demo.
            raise Forbidden("That order does not belong to the account with this email.")
        return customer

    def _items(self, order_id: str) -> list[dict]:
        rows = self._q(
            "SELECT p.sku, p.name, p.category, p.price_jpy, i.qty FROM order_items i "
            "JOIN products p ON p.sku=i.sku WHERE i.order_id=?", (order_id,))
        return [dict(r) for r in rows]

    def get_order(self, order_id: str, email: str) -> dict:
        o = self._order_row(order_id)
        customer = self._verify(o, email)
        items = self._items(o["id"])
        return {
            "order_id": o["id"], "customer": customer["name"], "tier": customer["tier"],
            "placed": o["placed"], "status": o["status"], "delivered": o["delivered"],
            "items": items, "total_jpy": sum(i["price_jpy"] * i["qty"] for i in items),
        }

    def list_orders(self, email: str) -> list[dict]:
        customer = self.customer_by_email(email)
        rows = self._q("SELECT id, placed, status FROM orders WHERE customer_id=? ORDER BY placed DESC",
                       (customer["id"],))
        return [dict(r) | {"items": [i["name"] for i in self._items(r["id"])]} for r in rows]

    # -------------------------------------------------------------- shipping
    def get_shipment(self, order_id: str, email: str) -> dict:
        o = self._order_row(order_id)
        self._verify(o, email)
        rows = self._q("SELECT * FROM shipments WHERE order_id=?", (o["id"],))
        if not rows:
            return {"order_id": o["id"], "status": o["status"],
                    "message": "No shipment yet." if o["status"] == "processing"
                    else "This order was cancelled, so nothing was shipped."}
        s = rows[0]
        events = [{"time": t, "location": loc, "event": ev} for t, loc, ev in json.loads(s["events"])]
        return {"order_id": o["id"], "status": o["status"], "carrier": s["carrier"],
                "tracking_number": s["tracking"], "estimated_delivery": s["eta"],
                "latest_event": events[-1], "history": events}

    # ---------------------------------------------------------------- returns
    def return_policy(self, category: str | None = None) -> dict:
        if category:
            key = category.lower().strip()
            if key not in data.RETURN_POLICY:
                raise NotFound(f"Unknown category {category!r}. Known: {', '.join(data.RETURN_POLICY)}.")
            return {key: data.RETURN_POLICY[key]}
        return dict(data.RETURN_POLICY)

    def check_return(self, order_id: str, sku: str, email: str) -> dict:
        order = self.get_order(order_id, email)
        item = next((i for i in order["items"] if i["sku"] == sku.strip().upper()), None)
        if not item:
            raise NotFound(f"SKU {sku} is not in order {order_id}.")
        policy = data.RETURN_POLICY[item["category"]]
        result = {"order_id": order["order_id"], "sku": item["sku"], "item": item["name"],
                  "category": item["category"], "policy": policy}
        if self._q("SELECT 1 FROM returns WHERE order_id=? AND sku=?", (order["order_id"], item["sku"])):
            return result | {"eligible": False, "reason": "A return for this item already exists."}
        if order["status"] != "delivered":
            return result | {"eligible": False,
                             "reason": f"Order is {order['status']}; returns open after delivery."}
        if not policy["returnable"]:
            return result | {"eligible": False, "reason": policy["notes"]}
        deadline = date.fromisoformat(order["delivered"]) + timedelta(days=policy["window_days"])
        if self.today > deadline:
            return result | {"eligible": False, "deadline": deadline.isoformat(),
                             "reason": f"The {policy['window_days']}-day return window ended on {deadline}."}
        return result | {"eligible": True, "deadline": deadline.isoformat(),
                         "refund_jpy": item["price_jpy"] * item["qty"]}

    def create_return(self, order_id: str, sku: str, reason: str, email: str) -> dict:
        check = self.check_return(order_id, sku, email)
        if not check["eligible"]:
            raise Forbidden(f"Not eligible for return: {check['reason']}")
        n = len(self._q("SELECT id FROM returns")) + 1
        rid = f"RMA-{n:04d}"
        self._w("INSERT INTO returns VALUES (?,?,?,?,?,?,?)",
                (rid, check["order_id"], check["sku"], reason, "label_sent",
                 check["refund_jpy"], self.today.isoformat()))
        return {"return_id": rid, "status": "label_sent", "refund_jpy": check["refund_jpy"],
                "next_step": "A prepaid return label was emailed. Refund is issued 3-5 days after the item arrives."}

    # ---------------------------------------------------------------- tickets
    def create_ticket(self, session_id: str, priority: str, reason: str, summary: str,
                      customer_email: str | None) -> dict:
        n = len(self._q("SELECT id FROM tickets")) + 1
        tid = f"TKT-{n:04d}"
        self._w("INSERT INTO tickets VALUES (?,?,?,?,?,?,?)",
                (tid, session_id, priority, reason, summary, customer_email, self.today.isoformat()))
        wait = {"urgent": "within 15 minutes", "high": "within 1 hour"}.get(priority, "within 24 hours")
        return {"ticket_id": tid, "priority": priority, "expected_response": wait,
                "message": "A human support agent has the full conversation summary."}

    def tickets(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM tickets ORDER BY id")]

    def returns(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM returns ORDER BY id")]
