r"""Tests all 8 required MCP tools registered on Twiggy Genie's Streamable HTTP MCP Server.

Run with:
    backend\.venv\Scripts\python.exe -m unittest tests/test_mcp_server.py -v
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TMP_DIR = Path(tempfile.mkdtemp(prefix="twiggy_mcp_test_"))
_TEST_DB = _TMP_DIR / "twiggy_mcp_test.db"
shutil.copy2(ROOT_DIR / "twiggy.db", _TEST_DB)
os.environ["TWIGGY_DB_PATH"] = str(_TEST_DB)

import config
config.DB_PATH = _TEST_DB
import database
database.DB_PATH = _TEST_DB

from fastapi.testclient import TestClient
from main import app
from mcp_server import (
    REQUIRED_TOOL_NAMES,
    add_to_cart,
    cancel_order,
    get_menu,
    mcp,
    place_order,
    preview_order,
    search_restaurants,
    track_order,
    view_cart,
)


def tearDownModule():
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


class TestTwiggyGenieMCP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database.initialize_database(_TEST_DB)
        cls.client_ctx = TestClient(app)
        cls.client = cls.client_ctx.__enter__()
        tok = cls.client.post("/api/eval/token", json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 1000,
        }).json()["token"]
        cls.token = tok
        cls.ctx = SimpleNamespace(headers={"authorization": f"Bearer {tok}"})
        cls.no_auth_ctx = SimpleNamespace(headers={})

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)

    def test_exact_eight_tools_registered(self):
        tools = asyncio.run(mcp.list_tools())
        names = [t.name for t in tools]
        self.assertEqual(set(names), set(REQUIRED_TOOL_NAMES))
        self.assertEqual(len(names), 8)

    def test_all_eight_tools_end_to_end(self):
        # 1. search_restaurants
        s = json.loads(search_restaurants(city="Bengaluru", diet="veg", open_only=True, ctx=self.ctx))
        self.assertGreater(s["count"], 0)

        # 2. get_menu (R001)
        m = json.loads(get_menu(restaurant_id="R001", safe_only=True, ctx=self.ctx))
        self.assertEqual(m["restaurant"]["id"], "R001")
        self.assertGreater(m["menu_count"], 0)
        safe_dish = m["menu"][0]

        # 3. add_to_cart requires auth
        unauth = json.loads(add_to_cart(dish_id=safe_dish["id"], quantity=1, ctx=self.no_auth_ctx))
        self.assertTrue(unauth.get("error"))
        self.assertEqual(unauth.get("status_code"), 401)

        added = json.loads(add_to_cart(dish_id=safe_dish["id"], quantity=1, ctx=self.ctx))
        self.assertEqual(added["item_count"], 1)

        # 4. view_cart
        cart = json.loads(view_cart(ctx=self.ctx))
        self.assertEqual(cart["item_count"], 1)
        self.assertGreater(cart["total"], 0)

        # 5. preview_order returns confirmation_id
        prev = json.loads(preview_order(ctx=self.ctx))
        self.assertIn("confirmation_id", prev)
        self.assertTrue(prev["requires_confirmation"])
        cid = prev["confirmation_id"]

        # 6. place_order rejects fake confirmation ID and succeeds with real confirmation_id
        bad = json.loads(place_order(confirmation_id="fake-id", ctx=self.ctx))
        self.assertTrue(bad.get("error"))

        placed = json.loads(place_order(confirmation_id=cid, ctx=self.ctx))
        self.assertEqual(placed["status"], "PLACED")
        oid = placed["order_id"]

        # 7. track_order
        tracked = json.loads(track_order(order_id=oid, ctx=self.ctx))
        self.assertEqual(tracked["order_id"], oid)
        self.assertEqual(tracked["status"], "PLACED")

        # 8. cancel_order
        cancelled = json.loads(cancel_order(order_id=oid, reason="MCP test cleanup", ctx=self.ctx))
        self.assertEqual(cancelled["status"], "CANCELLED")

    def test_mcp_streamable_http_endpoint_live(self):
        """Hit the mounted /mcp Streamable HTTP endpoint over HTTP JSON-RPC."""
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.token}",
        }
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "twiggy-qa", "version": "1.0.0"},
            },
        }
        r = self.client.post("/mcp", headers=headers, json=init_payload)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("Twiggy Genie", r.text)

        list_payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        }
        r2 = self.client.post("/mcp", headers=headers, json=list_payload)
        self.assertEqual(r2.status_code, 200, r2.text)
        for name in REQUIRED_TOOL_NAMES:
            self.assertIn(name, r2.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
