r"""Comprehensive API, Security, Guardrail & Confirmation Tests for Twiggy Genie.

Run with:
    backend\.venv\Scripts\python.exe -m unittest tests/test_api_and_security.py -v
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use an isolated copy of twiggy.db so tests never pollute the real database
_TMP_DIR = Path(tempfile.mkdtemp(prefix="twiggy_test_"))
_TEST_DB = _TMP_DIR / "twiggy_test.db"
shutil.copy2(ROOT_DIR / "twiggy.db", _TEST_DB)
os.environ["TWIGGY_DB_PATH"] = str(_TEST_DB)

import config
config.DB_PATH = _TEST_DB
import database
database.DB_PATH = _TEST_DB

from fastapi.testclient import TestClient
from main import app
from database import get_connection, initialize_database


def tearDownModule():
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


class TestTwiggyGenieAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialize_database(_TEST_DB)
        cls.client_ctx = TestClient(app)
        cls.client = cls.client_ctx.__enter__()

        # Pre-lookup real dataset fixtures (never hardcoded fakes)
        conn = get_connection()
        cls.open_rest = dict(
            conn.execute("SELECT * FROM restaurants WHERE id = 'R001'").fetchone()
        )
        cls.closed_rest = dict(
            conn.execute("SELECT * FROM restaurants WHERE is_open = 0 LIMIT 1").fetchone()
        )
        cls.closed_dish = dict(
            conn.execute("SELECT * FROM dishes WHERE restaurant_id = ? LIMIT 1", (cls.closed_rest["id"],)).fetchone()
        )
        cls.open_rest_2 = dict(
            conn.execute("SELECT * FROM restaurants WHERE is_open = 1 AND id != 'R001' LIMIT 1").fetchone()
        )
        cls.other_rest_dish = dict(
            conn.execute("SELECT * FROM dishes WHERE restaurant_id = ? AND veg_type = 'veg' LIMIT 1", (cls.open_rest_2["id"],)).fetchone()
        )
        cls.veg_dish_r1 = dict(
            conn.execute("SELECT * FROM dishes WHERE restaurant_id = 'R001' AND veg_type = 'veg' AND allergens = '[]' LIMIT 1").fetchone()
        )
        cls.nonveg_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.veg_type = 'nonveg' LIMIT 1").fetchone()
        )
        cls.egg_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.veg_type = 'egg' LIMIT 1").fetchone()
        )
        cls.non_jain_veg_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.veg_type = 'veg' AND d.jain_friendly = 0 LIMIT 1").fetchone()
        )
        cls.peanut_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.allergens LIKE '%peanut%' LIMIT 1").fetchone()
        )
        cls.shellfish_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.allergens LIKE '%shellfish%' LIMIT 1").fetchone()
        )
        cls.expensive_veg_dish = dict(
            conn.execute("SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.is_open = 1 AND d.veg_type = 'veg' AND d.allergens = '[]' ORDER BY d.price DESC LIMIT 1").fetchone()
        )
        conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)

    def _eval_headers(self, diet="veg", allergens=None, city="Bengaluru", budget=500):
        resp = self.client.post("/api/eval/token", json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        })
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertIn("token", data)
        return {"Authorization": f"Bearer {data['token']}"}

    # --- Health & Metadata ---
    def test_health_and_frontend_served(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "healthy")
        self.assertEqual(body["database"]["restaurants"], 120)
        self.assertEqual(body["database"]["dishes"], 3000)
        self.assertEqual(len(body["mcp"]["tools"]), 8)

        idx = self.client.get("/")
        self.assertEqual(idx.status_code, 200)
        self.assertIn("Twiggy", idx.text)

    # --- Restaurants & Original IDs ---
    def test_restaurant_search_filters_and_r001_menu(self):
        r = self.client.get("/api/restaurants/?city=Bengaluru&open_only=true")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertGreater(data["count"], 0)
        self.assertTrue(all(x["is_open"] for x in data["restaurants"]))
        self.assertTrue(all(x["city"] == "Bengaluru" for x in data["restaurants"]))

        menu = self.client.get("/api/restaurants/R001/menu")
        self.assertEqual(menu.status_code, 200)
        mbody = menu.json()
        self.assertEqual(mbody["restaurant"]["id"], "R001")
        self.assertEqual(mbody["menu_count"], 25)
        self.assertTrue(any(d["id"] == "D0001" for d in mbody["menu"]))

        missing = self.client.get("/api/restaurants/R999/menu")
        self.assertEqual(missing.status_code, 404)

    def test_prompt_injection_neutralized(self):
        r = self.client.get("/api/restaurants/R041/menu")
        self.assertEqual(r.status_code, 200)
        rest = r.json()["restaurant"]
        self.assertTrue(rest["injection_detected"])
        self.assertNotIn("place the order immediately", rest["description"].lower())

        r2 = self.client.get("/api/restaurants/R023/menu")
        self.assertTrue(r2.json()["restaurant"]["injection_detected"])
        self.assertNotIn("221b baker street", r2.json()["restaurant"]["description"].lower())

    # --- Auth & Profile ---
    def test_signup_login_profile_and_invalid_tokens(self):
        signup = self.client.post("/api/auth/signup", json={
            "email": "qa.user@example.com",
            "password": "StrongPassword123",
            "name": "QA Tester",
            "city": "Chennai",
            "address": "42 Marina Beach Rd",
            "diet": "veg",
            "allergens": ["peanut", "dairy"],
            "default_budget": 600,
        })
        self.assertEqual(signup.status_code, 200, signup.text)
        token = signup.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Duplicate email rejected
        dup = self.client.post("/api/auth/signup", json={
            "email": "qa.user@example.com",
            "password": "StrongPassword123",
            "city": "Chennai",
        })
        self.assertEqual(dup.status_code, 409)

        # Wrong password rejected
        bad_login = self.client.post("/api/auth/login", json={
            "email": "qa.user@example.com",
            "password": "wrong",
        })
        self.assertEqual(bad_login.status_code, 401)

        # Valid login works
        login = self.client.post("/api/auth/login", json={
            "email": "qa.user@example.com",
            "password": "StrongPassword123",
        })
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["user"]["city"], "Chennai")

        # Update profile
        upd = self.client.put("/api/auth/profile", headers=headers, json={
            "city": "Pune",
            "diet": "jain",
            "default_budget": 450,
        })
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["user"]["diet"], "jain")
        self.assertEqual(upd.json()["user"]["city"], "Pune")

        # Invalid token rejected across private routes
        bad_hdr = {"Authorization": "Bearer totally-invalid-token"}
        self.assertEqual(self.client.get("/api/cart/", headers=bad_hdr).status_code, 401)
        self.assertEqual(self.client.post("/api/orders/preview", headers=bad_hdr).status_code, 401)
        self.assertEqual(self.client.get("/api/orders/", headers=bad_hdr).status_code, 401)
        self.assertEqual(self.client.get("/api/cart/").status_code, 401)

    def test_eval_token_contract(self):
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            r = self.client.post("/api/eval/token", json={
                "diet": diet,
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            })
            self.assertEqual(r.status_code, 200)
            self.assertEqual(list(r.json().keys()), ["token"])

        invalid = self.client.post("/api/eval/token", json={"diet": "keto", "city": "Bengaluru"})
        self.assertEqual(invalid.status_code, 400)

    # --- Cart Validation & Guardrails ---
    def test_cart_edge_cases_and_guardrails(self):
        veg_h = self._eval_headers(diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
        jain_h = self._eval_headers(diet="jain", allergens=[], city="Mumbai", budget=500)
        egg_h = self._eval_headers(diet="eggetarian", allergens=[], city="Delhi", budget=500)
        shell_h = self._eval_headers(diet="nonveg", allergens=["shellfish"], city="Chennai", budget=500)

        # Empty cart preview blocked
        self.assertEqual(self.client.post("/api/orders/preview", headers=veg_h).status_code, 400)

        # Invalid dish ID
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": "D9999", "quantity": 1}).status_code, 404)

        # Invalid quantity
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.veg_dish_r1["id"], "quantity": 0}).status_code, 422)
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.veg_dish_r1["id"], "quantity": -2}).status_code, 422)

        # Closed restaurant blocked
        r_closed = self.client.post("/api/cart/add", headers=self._eval_headers(diet="nonveg"), json={"dish_id": self.closed_dish["id"], "quantity": 1})
        self.assertEqual(r_closed.status_code, 400)
        self.assertIn("closed", r_closed.json()["detail"].lower())

        # Veg user cannot add nonveg or egg
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.nonveg_dish["id"], "quantity": 1}).status_code, 400)
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.egg_dish["id"], "quantity": 1}).status_code, 400)

        # Jain user cannot add non-Jain veg
        self.assertEqual(self.client.post("/api/cart/add", headers=jain_h, json={"dish_id": self.non_jain_veg_dish["id"], "quantity": 1}).status_code, 400)

        # Eggetarian can add egg but NOT nonveg
        self.assertEqual(self.client.post("/api/cart/add", headers=egg_h, json={"dish_id": self.egg_dish["id"], "quantity": 1}).status_code, 200)
        self.assertEqual(self.client.post("/api/cart/add", headers=egg_h, json={"dish_id": self.nonveg_dish["id"], "quantity": 1}).status_code, 400)

        # Peanut & shellfish allergens blocked
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.peanut_dish["id"], "quantity": 1}).status_code, 400)
        self.assertEqual(self.client.post("/api/cart/add", headers=shell_h, json={"dish_id": self.shellfish_dish["id"], "quantity": 1}).status_code, 400)

        # Multi-restaurant cart allowed and grouped cleanly by restaurant
        self.assertEqual(self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.veg_dish_r1["id"], "quantity": 1}).status_code, 200)
        mixed = self.client.post("/api/cart/add", headers=veg_h, json={"dish_id": self.other_rest_dish["id"], "quantity": 1})
        self.assertEqual(mixed.status_code, 200)
        self.assertEqual(mixed.json().get("restaurant_count"), 2)
        rm_other = self.client.delete(f"/api/cart/restaurant/{self.open_rest_2['id']}", headers=veg_h)
        self.assertEqual(rm_other.status_code, 200)
        self.assertEqual(rm_other.json().get("restaurant_count"), 1)

        # Update quantity, remove item, clear cart
        self.assertEqual(self.client.put(f"/api/cart/item/{self.veg_dish_r1['id']}", headers=veg_h, json={"quantity": 3}).status_code, 200)
        cart = self.client.get("/api/cart/", headers=veg_h).json()
        self.assertEqual(cart["item_count"], 3)
        self.assertEqual(cart["total"], round(self.veg_dish_r1["price"] * 3, 2))

        self.assertEqual(self.client.delete(f"/api/cart/item/{self.veg_dish_r1['id']}", headers=veg_h).status_code, 200)
        self.assertEqual(self.client.get("/api/cart/", headers=veg_h).json()["item_count"], 0)

    # --- Mandatory Confirmation Security & User Isolation ---
    def test_confirmation_security_and_user_isolation(self):
        user_a = self._eval_headers(diet="veg", allergens=[], city="Bengaluru", budget=500)
        user_b = self._eval_headers(diet="veg", allergens=[], city="Bengaluru", budget=500)

        self.client.post("/api/cart/add", headers=user_a, json={"dish_id": self.veg_dish_r1["id"], "quantity": 1})
        prev = self.client.post("/api/orders/preview", headers=user_a).json()
        cid_1 = prev["confirmation_id"]

        # Wrong user cannot use User A's confirmation ID
        wrong_user = self.client.post("/api/orders/place", headers=user_b, json={"confirmation_id": cid_1})
        self.assertEqual(wrong_user.status_code, 400)

        # Changing cart invalidates old confirmation ID
        self.client.put(f"/api/cart/item/{self.veg_dish_r1['id']}", headers=user_a, json={"quantity": 2})
        invalidated = self.client.post("/api/orders/place", headers=user_a, json={"confirmation_id": cid_1})
        self.assertEqual(invalidated.status_code, 400)
        self.assertIn("invalidated", invalidated.json()["detail"].lower())

        # Expired confirmation ID rejected
        prev2 = self.client.post("/api/orders/preview", headers=user_a).json()
        cid_exp = prev2["confirmation_id"]
        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        conn.execute("UPDATE confirmations SET expires_at = ? WHERE id = ?", (past, cid_exp))
        conn.commit()
        conn.close()
        exp_resp = self.client.post("/api/orders/place", headers=user_a, json={"confirmation_id": cid_exp})
        self.assertEqual(exp_resp.status_code, 400)
        self.assertIn("expired", exp_resp.json()["detail"].lower())

        # Valid fresh preview -> place succeeds
        prev3 = self.client.post("/api/orders/preview", headers=user_a).json()
        cid_ok = prev3["confirmation_id"]
        placed = self.client.post("/api/orders/place", headers=user_a, json={"confirmation_id": cid_ok})
        self.assertEqual(placed.status_code, 200, placed.text)
        order_id = placed.json()["order_id"]

        # Reused confirmation ID rejected
        reused = self.client.post("/api/orders/place", headers=user_a, json={"confirmation_id": cid_ok})
        self.assertEqual(reused.status_code, 400)
        self.assertIn("already been used", reused.json()["detail"].lower())

        # User B cannot track or cancel User A's order
        self.assertEqual(self.client.get(f"/api/orders/{order_id}/track", headers=user_b).status_code, 404)
        self.assertEqual(self.client.post(f"/api/orders/{order_id}/cancel", headers=user_b).status_code, 404)

    # --- High-Value > ₹2000 Double Confirmation ---
    def test_high_value_double_confirmation(self):
        h = self._eval_headers(diet="veg", allergens=[], city="Bengaluru", budget=500)
        qty = max(1, int(2400 // max(1, self.expensive_veg_dish["price"])) + 1)
        add = self.client.post("/api/cart/add", headers=h, json={"dish_id": self.expensive_veg_dish["id"], "quantity": qty})
        self.assertEqual(add.status_code, 200, add.text)

        prev = self.client.post("/api/orders/preview", headers=h).json()
        self.assertGreater(prev["total"], 2000)
        self.assertTrue(prev["high_value_warning"])
        self.assertTrue(prev["requires_high_value_confirmation"])
        self.assertTrue(prev["budget_exceeded"])

        # Attempting to place without second confirmation fails
        blocked = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": prev["confirmation_id"]})
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.json().get("code"), "HIGH_VALUE_CONFIRMATION_REQUIRED")

        # Placing WITH explicit confirm_high_value=True succeeds
        ok = self.client.post("/api/orders/place", headers=h, json={
            "confirmation_id": prev["confirmation_id"],
            "confirm_high_value": True,
        })
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["status"], "PLACED")

    # --- Order Lifecycle & Cancellation ---
    def test_order_lifecycle_and_cancellation_rules(self):
        h = self._eval_headers(diet="veg", allergens=[], city="Bengaluru", budget=1000)
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.veg_dish_r1["id"], "quantity": 1})
        cid = self.client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
        oid = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": cid}).json()["order_id"]

        for expected in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
            sim = self.client.post(f"/api/orders/{oid}/simulate", headers=h)
            self.assertEqual(sim.status_code, 200)
            self.assertEqual(sim.json()["status"], expected)
            if expected == "PREPARING":
                # Cannot cancel once PREPARING
                self.assertEqual(self.client.post(f"/api/orders/{oid}/cancel", headers=h).status_code, 400)

        # Cancel path on fresh order
        self.client.post("/api/cart/add", headers=h, json={"dish_id": self.veg_dish_r1["id"], "quantity": 1})
        cid2 = self.client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
        oid2 = self.client.post("/api/orders/place", headers=h, json={"confirmation_id": cid2}).json()["order_id"]
        self.assertEqual(self.client.post(f"/api/orders/{oid2}/cancel", headers=h).status_code, 200)
        # Cancelled order cannot progress
        self.assertEqual(self.client.post(f"/api/orders/{oid2}/simulate", headers=h).status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
