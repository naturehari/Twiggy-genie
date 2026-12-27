r"""Automated Tests for Multi-Restaurant Cart & Multiple Simultaneous Orders.

Covers all 14 required test scenarios:
  1. Add dishes from two different restaurants.
  2. View grouped cart.
  3. Remove an item from one restaurant (and remove entire restaurant group).
  4. Checkout with two restaurants.
  5. Verify two independent orders are created (sharing checkout_group_id).
  6. Place a second order from the same restaurant.
  7. Verify previous orders remain unchanged.
  8. Track multiple orders independently.
  9. Cancel one order without affecting others.
 10. Verify invalid confirmation IDs are rejected.
 11. Verify expired confirmation IDs are rejected.
 12. Verify dietary and allergen restrictions still work.
 13. Verify closed restaurants cannot accept orders.
 14. Verify different users cannot access each other's orders.
Plus:
 15. Multi-restaurant AI agent commands, active orders list, reorder, and MCP tool flow.
 16. Consistent >₹2,000 double-confirmation across combined multi-restaurant checkout.

Run with:
    backend\.venv\Scripts\python.exe -m unittest tests/test_multi_restaurant_orders.py -v
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TMP_DIR = Path(tempfile.mkdtemp(prefix="twiggy_multi_test_"))
_TEST_DB = _TMP_DIR / "twiggy_multi_test.db"
shutil.copy2(ROOT_DIR / "twiggy.db", _TEST_DB)
os.environ["TWIGGY_DB_PATH"] = str(_TEST_DB)

import config
config.DB_PATH = _TEST_DB
import database
database.DB_PATH = _TEST_DB

from fastapi.testclient import TestClient
from main import app
from database import get_connection, initialize_database
from mcp_server import (
    add_to_cart as mcp_add_to_cart,
    cancel_order as mcp_cancel_order,
    place_order as mcp_place_order,
    preview_order as mcp_preview_order,
    track_order as mcp_track_order,
    view_cart as mcp_view_cart,
)


def tearDownModule():
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


class TestMultiRestaurantAndOrders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialize_database(_TEST_DB)
        cls.client_ctx = TestClient(app)
        cls.client = cls.client_ctx.__enter__()

        conn = get_connection()
        cls.rest_a = dict(conn.execute("SELECT * FROM restaurants WHERE id = 'R001'").fetchone())
        cls.rest_b = dict(
            conn.execute("SELECT * FROM restaurants WHERE is_open = 1 AND id != 'R001' LIMIT 1").fetchone()
        )
        cls.closed_rest = dict(
            conn.execute("SELECT * FROM restaurants WHERE is_open = 0 LIMIT 1").fetchone()
        )
        cls.a_dishes = [
            dict(r) for r in conn.execute(
                "SELECT * FROM dishes WHERE restaurant_id = ? AND veg_type = 'veg' AND allergens = '[]' LIMIT 2",
                (cls.rest_a["id"],),
            ).fetchall()
        ]
        cls.b_dishes = [
            dict(r) for r in conn.execute(
                "SELECT * FROM dishes WHERE restaurant_id = ? AND veg_type = 'veg' AND allergens = '[]' LIMIT 2",
                (cls.rest_b["id"],),
            ).fetchall()
        ]
        # Ensure we have at least 2 safe dishes in both restaurants; broaden if needed
        if len(cls.b_dishes) < 2:
            cls.rest_b = dict(
                conn.execute(
                    """
                    SELECT r.* FROM restaurants r
                    JOIN dishes d ON d.restaurant_id = r.id
                    WHERE r.is_open = 1 AND r.id != 'R001' AND d.veg_type = 'veg' AND d.allergens = '[]'
                    GROUP BY r.id HAVING COUNT(d.id) >= 2
                    LIMIT 1
                    """
                ).fetchone()
            )
            cls.b_dishes = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM dishes WHERE restaurant_id = ? AND veg_type = 'veg' AND allergens = '[]' LIMIT 2",
                    (cls.rest_b["id"],),
                ).fetchall()
            ]
        cls.closed_dish = dict(
            conn.execute("SELECT * FROM dishes WHERE restaurant_id = ? LIMIT 1", (cls.closed_rest["id"],)).fetchone()
        )
        cls.nonveg_dish = dict(
            conn.execute(
                "SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.veg_type = 'nonveg' LIMIT 1"
            ).fetchone()
        )
        cls.peanut_dish = dict(
            conn.execute(
                "SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.allergens LIKE '%peanut%' LIMIT 1"
            ).fetchone()
        )
        conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)

    def _new_user(self, diet="veg", allergens=None, city="Bengaluru", budget=500):
        resp = self.client.post("/api/eval/token", json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        })
        self.assertEqual(resp.status_code, 200, resp.text)
        tok = resp.json()["token"]
        return tok, {"Authorization": f"Bearer {tok}"}

    # Scenarios 1, 2, 3, 4, 5, 6, 7, 8, 9
    def test_full_multi_restaurant_cart_checkout_and_independent_lifecycle(self):
        tok, h = self._new_user(diet="veg", allergens=[], city="Bengaluru", budget=5000)

        # 1. Add dishes from two different restaurants
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[0]["id"], "quantity": 2}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[1]["id"], "quantity": 1}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[0]["id"], "quantity": 1}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[1]["id"], "quantity": 2}).status_code,
            200,
        )

        # 2. View grouped cart
        cart = self.client.get("/api/cart/", headers=h).json()
        self.assertEqual(cart["restaurant_count"], 2)
        self.assertEqual(len(cart["restaurant_groups"]), 2)
        group_map = {g["restaurant_id"]: g for g in cart["restaurant_groups"]}
        self.assertEqual(group_map[self.rest_a["id"]]["item_count"], 3)
        self.assertEqual(group_map[self.rest_b["id"]]["item_count"], 3)
        expected_a = round(self.a_dishes[0]["price"] * 2 + self.a_dishes[1]["price"], 2)
        expected_b = round(self.b_dishes[0]["price"] + self.b_dishes[1]["price"] * 2, 2)
        self.assertEqual(group_map[self.rest_a["id"]]["subtotal"], expected_a)
        self.assertEqual(group_map[self.rest_b["id"]]["subtotal"], expected_b)
        self.assertEqual(cart["total"], round(expected_a + expected_b, 2))

        # 3. Remove an item from one restaurant (leaves other items & restaurant untouched)
        rm = self.client.delete(f"/api/cart/item/{self.a_dishes[1]['id']}", headers=h)
        self.assertEqual(rm.status_code, 200)
        cart_after_rm = rm.json()
        self.assertEqual(cart_after_rm["restaurant_count"], 2)
        gm2 = {g["restaurant_id"]: g for g in cart_after_rm["restaurant_groups"]}
        self.assertEqual(gm2[self.rest_a["id"]]["item_count"], 2)
        self.assertEqual(gm2[self.rest_b["id"]]["item_count"], 3)

        # Re-add item & verify remove-entire-restaurant endpoint works cleanly
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[1]["id"], "quantity": 1})
        rm_rest = self.client.delete(f"/api/cart/restaurant/{self.rest_b['id']}", headers=h)
        self.assertEqual(rm_rest.status_code, 200)
        self.assertEqual(rm_rest.json()["restaurant_count"], 1)
        # Re-add Restaurant B items for split checkout
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[0]["id"], "quantity": 1})
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[1]["id"], "quantity": 1})

        # 4. Checkout preview with two restaurants
        prev_resp = self.client.post("/api/orders/preview", headers=h)
        self.assertEqual(prev_resp.status_code, 200, prev_resp.text)
        prev = prev_resp.json()
        self.assertTrue(prev["is_multi_restaurant"])
        self.assertEqual(prev["order_count"], 2)
        self.assertEqual(len(prev["planned_orders"]), 2)
        self.assertTrue(prev["checkout_group_id"].startswith("CHK-"))

        # 5. Place -> verify two independent orders created sharing checkout_group_id
        place_resp = self.client.post("/api/orders/place", headers=h, json={
            "confirmation_id": prev["confirmation_id"],
            "confirm_high_value": prev["high_value_warning"],
        })
        self.assertEqual(place_resp.status_code, 200, place_resp.text)
        placed = place_resp.json()
        self.assertEqual(placed["order_count"], 2)
        self.assertEqual(len(placed["orders"]), 2)
        order_a, order_b = placed["orders"][0], placed["orders"][1]
        self.assertNotEqual(order_a["order_id"], order_b["order_id"])
        self.assertEqual(order_a["checkout_group_id"], placed["checkout_group_id"])
        self.assertEqual(order_b["checkout_group_id"], placed["checkout_group_id"])
        self.assertEqual(order_a["status"], "PLACED")
        self.assertEqual(order_b["status"], "PLACED")
        # Cart is now empty
        self.assertEqual(self.client.get("/api/cart/", headers=h).json()["item_count"], 0)

        # 6. Place a second order from the SAME restaurant (Restaurant A again)
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[0]["id"], "quantity": 1})
        prev_repeat = self.client.post("/api/orders/preview", headers=h).json()
        repeat_resp = self.client.post("/api/orders/place", headers=h, json={
            "confirmation_id": prev_repeat["confirmation_id"],
        })
        self.assertEqual(repeat_resp.status_code, 200, repeat_resp.text)
        order_a2 = repeat_resp.json()["orders"][0]
        self.assertNotEqual(order_a2["order_id"], order_a["order_id"])
        self.assertEqual(order_a2["restaurant_id"], self.rest_a["id"])

        # 7. Verify previous orders remain unchanged
        hist = self.client.get("/api/orders/", headers=h).json()
        self.assertEqual(hist["count"], 3)
        self.assertEqual(hist["summary"]["active"], 3)
        ids = {o["order_id"] for o in hist["orders"]}
        self.assertEqual(ids, {order_a["order_id"], order_b["order_id"], order_a2["order_id"]})

        # 8. Track multiple orders independently (advance only Order A to PREPARING)
        self.assertEqual(self.client.post(f"/api/orders/{order_a['order_id']}/simulate", headers=h).json()["status"], "ACCEPTED")
        self.assertEqual(self.client.post(f"/api/orders/{order_a['order_id']}/simulate", headers=h).json()["status"], "PREPARING")
        self.assertEqual(self.client.get(f"/api/orders/{order_a['order_id']}/track", headers=h).json()["status"], "PREPARING")
        self.assertEqual(self.client.get(f"/api/orders/{order_b['order_id']}/track", headers=h).json()["status"], "PLACED")
        self.assertEqual(self.client.get(f"/api/orders/{order_a2['order_id']}/track", headers=h).json()["status"], "PLACED")

        # 9. Cancel Order B without affecting Order A or Order A2
        c_resp = self.client.post(f"/api/orders/{order_b['order_id']}/cancel", headers=h)
        self.assertEqual(c_resp.status_code, 200)
        self.assertEqual(self.client.get(f"/api/orders/{order_b['order_id']}/track", headers=h).json()["status"], "CANCELLED")
        self.assertEqual(self.client.get(f"/api/orders/{order_a['order_id']}/track", headers=h).json()["status"], "PREPARING")
        self.assertEqual(self.client.get(f"/api/orders/{order_a2['order_id']}/track", headers=h).json()["status"], "PLACED")

        # Active/Cancelled history filters work
        active_hist = self.client.get("/api/orders/?status=active", headers=h).json()
        cancelled_hist = self.client.get("/api/orders/?status=cancelled", headers=h).json()
        self.assertEqual(active_hist["count"], 2)
        self.assertEqual(cancelled_hist["count"], 1)

        # Reorder adds previous order's items into a fresh cart without touching history
        ro = self.client.post(f"/api/orders/{order_a['order_id']}/reorder", headers=h)
        self.assertEqual(ro.status_code, 200)
        self.assertGreater(ro.json()["item_count"], 0)

    # Scenarios 10 & 11: Invalid & Expired confirmations rejected
    def test_invalid_reused_and_expired_confirmations(self):
        _, h = self._new_user(diet="veg", allergens=[], city="Bengaluru", budget=2000)
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[0]["id"], "quantity": 1})
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[0]["id"], "quantity": 1})

        # 10. Invalid confirmation ID rejected
        bad = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": "invalid-cid-000"})
        self.assertEqual(bad.status_code, 400)

        # 11. Expired confirmation ID rejected
        prev = self.client.post("/api/orders/preview", headers=h).json()
        cid = prev["confirmation_id"]
        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        conn.execute("UPDATE confirmations SET expires_at = ? WHERE id = ?", (past, cid))
        conn.commit()
        conn.close()
        exp = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": cid})
        self.assertEqual(exp.status_code, 400)
        self.assertIn("expired", exp.json()["detail"].lower())

    # Scenarios 12 & 13: Guardrails & Closed restaurants still enforced
    def test_diet_allergen_and_closed_restaurant_guardrails(self):
        _, h = self._new_user(diet="veg", allergens=["peanut"], city="Bengaluru", budget=2000)
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.nonveg_dish["id"], "quantity": 1}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/cart/add", headers=h, json={"dish_id": self.peanut_dish["id"], "quantity": 1}).status_code,
            400,
        )
        # 13. Closed restaurant blocked
        closed = self.client.post("/api/cart/add", headers=h, json={"dish_id": self.closed_dish["id"], "quantity": 1})
        self.assertEqual(closed.status_code, 400)
        self.assertIn("closed", closed.json()["detail"].lower())

    # Scenario 14: User isolation
    def test_user_isolation_on_multi_orders(self):
        _, h1 = self._new_user(diet="veg", city="Bengaluru", budget=5000)
        _, h2 = self._new_user(diet="veg", city="Bengaluru", budget=5000)
        self.client.post("/api/cart/add", headers=h1, json={"dish_id": self.a_dishes[0]["id"], "quantity": 1})
        self.client.post("/api/cart/add", headers=h1, json={"dish_id": self.b_dishes[0]["id"], "quantity": 1})
        prev = self.client.post("/api/orders/preview", headers=h1).json()
        cid = prev["confirmation_id"]

        # User 2 cannot confirm User 1's checkout
        self.assertEqual(
            self.client.post("/api/orders/place", headers=h2, json={"confirmation_id": cid}).status_code,
            400,
        )
        placed = self.client.post("/api/orders/place", headers=h1, json={
            "confirmation_id": cid,
            "confirm_high_value": prev["high_value_warning"],
        }).json()
        for oid in placed["order_ids"]:
            self.assertEqual(self.client.get(f"/api/orders/{oid}/track", headers=h2).status_code, 404)
            self.assertEqual(self.client.post(f"/api/orders/{oid}/cancel", headers=h2).status_code, 404)
            self.assertEqual(self.client.post(f"/api/orders/{oid}/simulate", headers=h2).status_code, 404)

    # Scenario 15: Multi-restaurant AI agent + MCP tools + combined >₹2000 rule
    def test_agent_and_mcp_multi_restaurant_flow(self):
        tok, h = self._new_user(diet="veg", allergens=[], city="Bengaluru", budget=5000)
        ctx = SimpleNamespace(headers={"authorization": f"Bearer {tok}"})

        # MCP add from 2 restaurants
        mcp_add_to_cart(dish_id=self.a_dishes[0]["id"], quantity=2, ctx=ctx)
        mcp_add_to_cart(dish_id=self.b_dishes[0]["id"], quantity=2, ctx=ctx)
        cart = json.loads(mcp_view_cart(ctx=ctx))
        self.assertEqual(cart["restaurant_count"], 2)
        prev = json.loads(mcp_preview_order(ctx=ctx))
        self.assertEqual(prev["order_count"], 2)

        placed = json.loads(mcp_place_order(
            confirmation_id=prev["confirmation_id"],
            confirm_high_value=prev["high_value_warning"],
            ctx=ctx,
        ))
        self.assertEqual(placed["order_count"], 2)
        oid1, oid2 = placed["order_ids"][0], placed["order_ids"][1]
        self.assertEqual(json.loads(mcp_track_order(order_id=oid1, ctx=ctx))["status"], "PLACED")
        self.assertEqual(json.loads(mcp_cancel_order(order_id=oid2, ctx=ctx))["status"], "CANCELLED")
        self.assertEqual(json.loads(mcp_track_order(order_id=oid1, ctx=ctx))["status"], "PLACED")

        # AI agent "show all my active orders" & "add X from A and Y from B"
        active_msg = self.client.post("/api/chat/message", headers=h, json={
            "message": "show all my active orders",
            "session_id": "multi-chat",
        }).json()
        self.assertIn(f"#{oid1}", active_msg["reply"])
        self.assertNotIn(f"#{oid2}", active_msg["reply"])

        multi_msg = self.client.post("/api/chat/message", headers=h, json={
            "message": f"Add {self.a_dishes[0]['id']} and {self.b_dishes[0]['id']}",
            "session_id": "multi-chat",
        }).json()
        self.assertEqual(multi_msg["metadata"].get("order_count"), 2)
        self.assertIn("Multi-Restaurant", multi_msg["reply"])

    # Scenario 16: High-value >₹2000 rule enforced on combined multi-restaurant total
    def test_combined_high_value_threshold(self):
        _, h = self._new_user(diet="veg", allergens=[], city="Bengaluru", budget=5000)
        qty_a = max(1, int(1200 // max(1, self.a_dishes[0]["price"])) + 1)
        qty_b = max(1, int(1200 // max(1, self.b_dishes[0]["price"])) + 1)
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.a_dishes[0]["id"], "quantity": qty_a})
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.b_dishes[0]["id"], "quantity": qty_b})
        prev = self.client.post("/api/orders/preview", headers=h).json()
        self.assertGreater(prev["total"], 2000)
        self.assertTrue(prev["high_value_warning"])

        blocked = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": prev["confirmation_id"]})
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.json().get("code"), "HIGH_VALUE_CONFIRMATION_REQUIRED")

        ok = self.client.post("/api/orders/place", headers=h, json={
            "confirmation_id": prev["confirmation_id"],
            "confirm_high_value": True,
        })
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["order_count"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
