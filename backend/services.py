"""Shared commerce service layer for Twiggy Genie.

Single source of truth called by FastAPI REST routes, the remote MCP server,
and the Genie AI ordering agent so every interface enforces identical business
logic, SQLite persistence, dietary/allergen guardrails, and confirmation rules.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from config import (
    CANCELLABLE_STAGES,
    CONFIRMATION_TTL_MINUTES,
    HIGH_VALUE_THRESHOLD,
    MAX_ITEM_QUANTITY,
    ORDER_STAGES,
)
from database import get_connection
from media import get_cuisine_image, get_dish_image, get_restaurant_image
from security import (
    check_allergen_conflicts,
    check_diet_compatibility,
    compute_cart_hash,
    estimate_eta_minutes,
    get_user_by_token,
    invalidate_user_confirmations,
    normalize_allergen_name,
    normalize_diet,
    parse_allergens,
    sanitize_untrusted_text,
    validate_dish_safety,
)


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.details = details or {}


def _require_user(conn, token: str | None):
    user = get_user_by_token(conn, token)
    if not user:
        raise ServiceError(401, "Invalid or missing bearer token")
    return user


def _format_restaurant(row, user_city: str | None = None, avg_price: float | None = None, min_prep: int | None = None) -> dict[str, Any]:
    raw_desc = row["description"] or ""
    safe_desc, injection_detected = sanitize_untrusted_text(raw_desc)
    eta = estimate_eta_minutes(min_prep or 15, row["lat"], row["lng"], user_city or row["city"])
    result = {
        "id": row["id"],
        "name": row["name"],
        "city": row["city"],
        "cuisine": row["cuisine"],
        "description": safe_desc,
        "injection_detected": injection_detected,
        "lat": row["lat"],
        "lng": row["lng"],
        "rating": round(float(row["rating"]), 1) if row["rating"] is not None else 4.0,
        "open_hours": row["open_hours"] or "10:00-23:00",
        "is_open": bool(row["is_open"]),
        "price_band": int(row["price_band"] or 2),
        "estimated_eta_minutes": eta,
        "image_url": get_restaurant_image(row["id"], row["cuisine"]),
        "cuisine_image_url": get_cuisine_image(row["cuisine"]),
    }
    if avg_price is not None:
        result["avg_dish_price"] = round(float(avg_price), 0)
    return result


def _format_dish(row, cuisine: str | None = None, rest_lat: float | None = None, rest_lng: float | None = None, city: str | None = None) -> dict[str, Any]:
    allergens = parse_allergens(row["allergens"])
    eta = estimate_eta_minutes(row["prep_minutes"], rest_lat, rest_lng, city)
    return {
        "id": row["id"],
        "restaurant_id": row["restaurant_id"] if "restaurant_id" in row.keys() else None,
        "name": row["name"],
        "veg_type": row["veg_type"] or "veg",
        "jain_friendly": bool(row["jain_friendly"]),
        "spice_level": int(row["spice_level"] or 1),
        "allergens": allergens,
        "price": round(float(row["price"]), 2),
        "prep_minutes": int(row["prep_minutes"] or 15),
        "estimated_eta_minutes": eta,
        "rating": round(float(row["rating"]), 1) if row["rating"] is not None else 4.0,
        "image_url": get_dish_image(row["id"], row["name"], cuisine),
    }


# ---------------------------------------------------------------------------
# 1. Search Restaurants
# ---------------------------------------------------------------------------

def search_restaurants_service(
    city: str | None = None,
    cuisine: str | None = None,
    q: str | None = None,
    diet: str | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: float | None = None,
    min_rating: float | None = None,
    price_band: int | None = None,
    open_only: bool = False,
    exclude_allergens: list[str] | None = None,
    max_eta: int | None = None,
    sort: str = "rating",
    token: str | None = None,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = get_user_by_token(conn, token) if token else None
        effective_city = city
        effective_diet = diet
        if veg_only and not effective_diet:
            effective_diet = "veg"
        if jain_only:
            effective_diet = "jain"
        if effective_diet:
            try:
                effective_diet = normalize_diet(effective_diet)
            except ValueError as exc:
                raise ServiceError(400, str(exc))

        blocked_allergens = [normalize_allergen_name(a) for a in (exclude_allergens or []) if a.strip()]
        if user and not blocked_allergens and exclude_allergens is None:
            # Don't hide restaurants silently when browsing unfiltered without explicit request
            pass

        sql = """
            SELECT r.*,
                   AVG(d.price) AS avg_dish_price,
                   MIN(d.prep_minutes) AS min_prep
            FROM restaurants r
            LEFT JOIN dishes d ON d.restaurant_id = r.id
            WHERE 1=1
        """
        params: list[Any] = []

        if effective_city:
            sql += " AND LOWER(r.city) = LOWER(?)"
            params.append(effective_city.strip())

        if cuisine:
            sql += " AND LOWER(r.cuisine) LIKE LOWER(?)"
            params.append(f"%{cuisine.strip()}%")

        if min_rating is not None:
            sql += " AND r.rating >= ?"
            params.append(float(min_rating))

        if price_band is not None:
            sql += " AND r.price_band <= ?"
            params.append(int(price_band))

        if open_only:
            sql += " AND r.is_open = 1"

        if q and q.strip():
            term = f"%{q.strip()}%"
            sql += """
                AND (
                    LOWER(r.name) LIKE LOWER(?)
                    OR LOWER(r.cuisine) LIKE LOWER(?)
                    OR LOWER(r.city) LIKE LOWER(?)
                    OR EXISTS (
                        SELECT 1 FROM dishes dx
                        WHERE dx.restaurant_id = r.id AND LOWER(dx.name) LIKE LOWER(?)
                    )
                )
            """
            params.extend([term, term, term, term])

        sql += " GROUP BY r.id"
        rows = conn.execute(sql, params).fetchall()

        results = []
        for row in rows:
            # Check dish-level constraints (diet, price, allergens)
            if effective_diet or max_price is not None or blocked_allergens:
                dishes = conn.execute(
                    "SELECT * FROM dishes WHERE restaurant_id = ?",
                    (row["id"],),
                ).fetchall()
                matching = 0
                for d in dishes:
                    dd = dict(d)
                    if effective_diet:
                        ok, _ = check_diet_compatibility(dd, effective_diet)
                        if not ok:
                            continue
                    if max_price is not None and float(dd["price"]) > float(max_price):
                        continue
                    if blocked_allergens and check_allergen_conflicts(dd, blocked_allergens):
                        continue
                    matching += 1
                if matching == 0:
                    continue

            item = _format_restaurant(
                row,
                user_city=user["city"] if user else effective_city,
                avg_price=row["avg_dish_price"],
                min_prep=row["min_prep"],
            )
            if max_eta is not None and item["estimated_eta_minutes"] > max_eta:
                continue
            results.append(item)

        if sort == "price_asc":
            results.sort(key=lambda r: (not r["is_open"], r.get("avg_dish_price", 9999), -r["rating"]))
        elif sort == "price_desc":
            results.sort(key=lambda r: (not r["is_open"], -r.get("avg_dish_price", 0), -r["rating"]))
        elif sort == "eta":
            results.sort(key=lambda r: (not r["is_open"], r["estimated_eta_minutes"], -r["rating"]))
        else:
            results.sort(key=lambda r: (not r["is_open"], -r["rating"], r["name"]))

        return {
            "count": len(results),
            "restaurants": results,
            "filters": {
                "city": effective_city,
                "cuisine": cuisine,
                "q": q,
                "diet": effective_diet,
                "max_price": max_price,
                "min_rating": min_rating,
                "open_only": open_only,
            },
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 2. Get Menu
# ---------------------------------------------------------------------------

def get_menu_service(
    restaurant_id: str,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    max_price: float | None = None,
    max_spice: int | None = None,
    jain_only: bool = False,
    q: str | None = None,
    safe_only: bool = False,
    token: str | None = None,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = get_user_by_token(conn, token) if token else None
        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id.strip().upper(),),
        ).fetchone()
        if not restaurant:
            restaurant = conn.execute(
                "SELECT * FROM restaurants WHERE LOWER(id) = LOWER(?) OR LOWER(name) = LOWER(?)",
                (restaurant_id.strip(), restaurant_id.strip()),
            ).fetchone()
        if not restaurant:
            raise ServiceError(404, f"Restaurant '{restaurant_id}' not found")

        effective_diet = diet
        if jain_only:
            effective_diet = "jain"
        elif safe_only and user and not effective_diet:
            effective_diet = user["diet"]

        if effective_diet:
            try:
                effective_diet = normalize_diet(effective_diet)
            except ValueError as exc:
                raise ServiceError(400, str(exc))

        blocked = [normalize_allergen_name(a) for a in (exclude_allergens or []) if a.strip()]
        if safe_only and user:
            blocked = sorted(set(blocked) | set(parse_allergens(user["allergens"])))

        dishes_rows = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ? ORDER BY rating DESC, price ASC",
            (restaurant["id"],),
        ).fetchall()

        menu = []
        filtered_out = 0
        for d in dishes_rows:
            dd = _format_dish(
                d,
                cuisine=restaurant["cuisine"],
                rest_lat=restaurant["lat"],
                rest_lng=restaurant["lng"],
                city=user["city"] if user else restaurant["city"],
            )
            if q and q.strip() and q.strip().lower() not in dd["name"].lower():
                filtered_out += 1
                continue
            if max_price is not None and dd["price"] > float(max_price):
                filtered_out += 1
                continue
            if max_spice is not None and dd["spice_level"] > int(max_spice):
                filtered_out += 1
                continue
            if effective_diet:
                ok, _ = check_diet_compatibility(dd, effective_diet)
                if not ok:
                    filtered_out += 1
                    continue
            if blocked and check_allergen_conflicts(dd, blocked):
                filtered_out += 1
                continue

            # Annotate safety relative to authenticated user even when safe_only=False
            if user:
                safety = validate_dish_safety(dd, user)
                dd["safe_for_user"] = safety["safe"]
                dd["safety_warnings"] = safety["reasons"]
            menu.append(dd)

        min_prep = min((d["prep_minutes"] for d in menu), default=15)
        avg_price = (sum(d["price"] for d in menu) / len(menu)) if menu else None

        return {
            "restaurant": _format_restaurant(
                restaurant,
                user_city=user["city"] if user else restaurant["city"],
                avg_price=avg_price,
                min_prep=min_prep,
            ),
            "menu_count": len(menu),
            "filtered_out_count": filtered_out,
            "menu": menu,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Cart Helpers & Multi-Restaurant Operations
# ---------------------------------------------------------------------------

def _group_items_by_restaurant(items: list[dict[str, Any]], user_city: str | None = None) -> list[dict[str, Any]]:
    groups_map: dict[str, dict[str, Any]] = {}
    for item in items:
        rid = item["restaurant_id"]
        if rid not in groups_map:
            groups_map[rid] = {
                "restaurant_id": rid,
                "restaurant_name": item["restaurant_name"],
                "cuisine": item.get("restaurant_cuisine") or "",
                "city": item.get("restaurant_city") or "",
                "is_open": bool(item.get("is_open", True)),
                "image_url": get_restaurant_image(rid, item.get("restaurant_cuisine")),
                "lat": item.get("lat"),
                "lng": item.get("lng"),
                "items": [],
                "item_count": 0,
                "subtotal": 0.0,
                "max_prep": 15,
            }
        g = groups_map[rid]
        g["items"].append(item)
        g["item_count"] += int(item["quantity"])
        g["subtotal"] = round(g["subtotal"] + float(item["subtotal"]), 2)
        g["max_prep"] = max(g["max_prep"], int(item.get("prep_minutes", 15)))

    groups = []
    for g in groups_map.values():
        eta = estimate_eta_minutes(g["max_prep"], g["lat"], g["lng"], user_city or g["city"])
        groups.append({
            "restaurant_id": g["restaurant_id"],
            "restaurant_name": g["restaurant_name"],
            "cuisine": g["cuisine"],
            "city": g["city"],
            "is_open": g["is_open"],
            "image_url": g["image_url"],
            "items": g["items"],
            "item_count": g["item_count"],
            "subtotal": round(g["subtotal"], 2),
            "estimated_eta_minutes": eta,
        })
    return groups


def _build_cart_payload(conn, user) -> dict[str, Any]:
    cart = conn.execute(
        "SELECT id FROM carts WHERE user_id = ?",
        (user["id"],),
    ).fetchone()

    budget = float(user["default_budget"] if user["default_budget"] is not None else 500)
    if not cart:
        return {
            "items": [],
            "restaurant_groups": [],
            "restaurant_count": 0,
            "restaurant": None,
            "item_count": 0,
            "total": 0.0,
            "budget": budget,
            "budget_exceeded": False,
            "budget_warning": None,
            "high_value_warning": False,
            "high_value_threshold": HIGH_VALUE_THRESHOLD,
            "estimated_eta_minutes": 0,
            "safety_issues": [],
        }

    rows = conn.execute(
        """
        SELECT d.id, d.id AS dish_id, d.name, d.price, d.veg_type,
               d.jain_friendly, d.spice_level, d.allergens, d.prep_minutes,
               d.rating, d.restaurant_id,
               r.name AS restaurant_name, r.cuisine AS restaurant_cuisine,
               r.is_open, r.city AS restaurant_city, r.lat, r.lng,
               ci.quantity,
               ROUND(d.price * ci.quantity, 2) AS subtotal
        FROM cart_items ci
        JOIN dishes d ON d.id = ci.dish_id
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE ci.cart_id = ?
        ORDER BY r.id ASC, ci.id ASC
        """,
        (cart["id"],),
    ).fetchall()

    items = []
    safety_issues = []
    for row in rows:
        item = {
            "id": row["id"],
            "dish_id": row["dish_id"],
            "name": row["name"],
            "price": round(float(row["price"]), 2),
            "quantity": int(row["quantity"]),
            "subtotal": round(float(row["subtotal"]), 2),
            "veg_type": row["veg_type"] or "veg",
            "jain_friendly": bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"] or 1),
            "allergens": parse_allergens(row["allergens"]),
            "prep_minutes": int(row["prep_minutes"] or 15),
            "restaurant_id": row["restaurant_id"],
            "restaurant_name": row["restaurant_name"],
            "restaurant_cuisine": row["restaurant_cuisine"] or "",
            "restaurant_city": row["restaurant_city"] or "",
            "lat": row["lat"],
            "lng": row["lng"],
            "is_open": bool(row["is_open"]),
            "image_url": get_dish_image(row["dish_id"], row["name"], row["restaurant_cuisine"]),
        }
        check = validate_dish_safety(item, user)
        if not check["safe"]:
            safety_issues.extend(check["reasons"])
        item["safe_for_user"] = check["safe"]
        items.append(item)

    restaurant_groups = _group_items_by_restaurant(items, user["city"])
    total = round(sum(i["subtotal"] for i in items), 2)
    item_count = sum(i["quantity"] for i in items)
    budget_exceeded = total > budget
    high_value_warning = total > HIGH_VALUE_THRESHOLD
    eta = max((g["estimated_eta_minutes"] for g in restaurant_groups), default=0)

    restaurant_info = None
    if restaurant_groups:
        first_g = restaurant_groups[0]
        restaurant_info = {
            "id": first_g["restaurant_id"],
            "name": first_g["restaurant_name"],
            "cuisine": first_g["cuisine"],
            "is_open": first_g["is_open"],
            "city": first_g["city"],
            "image_url": first_g["image_url"],
        }

    warning = None
    if budget_exceeded:
        warning = (
            f"Cart total ₹{total:.0f} exceeds your default budget of ₹{budget:.0f} "
            f"(by ₹{total - budget:.0f})."
        )

    return {
        "items": items,
        "restaurant_groups": restaurant_groups,
        "restaurant_count": len(restaurant_groups),
        "restaurant": restaurant_info,
        "item_count": item_count,
        "total": total,
        "budget": budget,
        "budget_exceeded": budget_exceeded,
        "budget_warning": warning,
        "high_value_warning": high_value_warning,
        "high_value_threshold": HIGH_VALUE_THRESHOLD,
        "estimated_eta_minutes": eta,
        "safety_issues": safety_issues,
    }


def add_to_cart_service(
    token: str | None,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> dict[str, Any]:
    if not isinstance(quantity, int) or quantity <= 0:
        raise ServiceError(400, "Quantity must be a positive integer")
    if quantity > MAX_ITEM_QUANTITY:
        raise ServiceError(400, f"Quantity cannot exceed {MAX_ITEM_QUANTITY} per item")

    conn = get_connection()
    try:
        user = _require_user(conn, token)
        dish = conn.execute(
            """
            SELECT d.*, r.name AS restaurant_name, r.is_open, r.cuisine
            FROM dishes d
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE d.id = ?
            """,
            (dish_id.strip().upper(),),
        ).fetchone()
        if not dish:
            raise ServiceError(404, f"Dish '{dish_id}' not found")

        if not dish["is_open"]:
            raise ServiceError(
                400,
                f"Cannot add item: '{dish['restaurant_name']}' is currently closed.",
                {"code": "RESTAURANT_CLOSED", "restaurant_id": dish["restaurant_id"]},
            )

        # Mandatory backend dietary & allergen guardrails
        safety = validate_dish_safety(dict(dish), user)
        if not safety["safe"]:
            raise ServiceError(
                400,
                " ".join(safety["reasons"]),
                {
                    "code": "SAFETY_GUARDRAIL_BLOCK",
                    "diet_ok": safety["diet_ok"],
                    "allergen_conflicts": safety["allergen_conflicts"],
                    "dish_id": dish["id"],
                    "dish_name": dish["name"],
                },
            )

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        if not cart:
            cursor = conn.execute("INSERT INTO carts (user_id) VALUES (?)", (user["id"],))
            cart_id = cursor.lastrowid
        else:
            cart_id = cart["id"]

        # Multi-restaurant ordering is enabled by default!
        # Optional replace_cart=True still clears prior items if explicitly requested.
        if replace_cart:
            conn.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart_id,))

        existing_item = conn.execute(
            "SELECT id, quantity FROM cart_items WHERE cart_id = ? AND dish_id = ?",
            (cart_id, dish["id"]),
        ).fetchone()
        if existing_item:
            new_qty = existing_item["quantity"] + quantity
            if new_qty > MAX_ITEM_QUANTITY:
                raise ServiceError(400, f"Total quantity cannot exceed {MAX_ITEM_QUANTITY} per item")
            conn.execute(
                "UPDATE cart_items SET quantity = ? WHERE id = ?",
                (new_qty, existing_item["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO cart_items (cart_id, dish_id, quantity) VALUES (?, ?, ?)",
                (cart_id, dish["id"], quantity),
            )

        # Any cart mutation invalidates prior order confirmations
        invalidate_user_confirmations(conn, user["id"])
        conn.commit()

        payload = _build_cart_payload(conn, user)
        rc = payload["restaurant_count"]
        suffix = f" ({rc} restaurants in cart)" if rc > 1 else ""
        payload["message"] = f"Added {quantity} × {dish['name']} from {dish['restaurant_name']} to your cart{suffix}."
        return payload
    finally:
        conn.close()


def view_cart_service(token: str | None) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        return _build_cart_payload(conn, user)
    finally:
        conn.close()


def update_cart_item_service(token: str | None, dish_id: str, quantity: int) -> dict[str, Any]:
    if not isinstance(quantity, int) or quantity < 0:
        raise ServiceError(400, "Quantity must be zero or a positive integer")
    if quantity > MAX_ITEM_QUANTITY:
        raise ServiceError(400, f"Quantity cannot exceed {MAX_ITEM_QUANTITY} per item")

    conn = get_connection()
    try:
        user = _require_user(conn, token)
        cart = conn.execute("SELECT id FROM carts WHERE user_id = ?", (user["id"],)).fetchone()
        if not cart:
            raise ServiceError(404, "Cart is empty")

        existing = conn.execute(
            "SELECT id FROM cart_items WHERE cart_id = ? AND dish_id = ?",
            (cart["id"], dish_id.strip().upper()),
        ).fetchone()
        if not existing:
            raise ServiceError(404, f"Dish '{dish_id}' is not in your cart")

        if quantity == 0:
            conn.execute("DELETE FROM cart_items WHERE id = ?", (existing["id"],))
            msg = "Item removed from cart."
        else:
            conn.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (quantity, existing["id"]))
            msg = "Cart quantity updated."

        invalidate_user_confirmations(conn, user["id"])
        conn.commit()
        payload = _build_cart_payload(conn, user)
        payload["message"] = msg
        return payload
    finally:
        conn.close()


def remove_cart_item_service(token: str | None, dish_id: str) -> dict[str, Any]:
    return update_cart_item_service(token, dish_id, 0)


def remove_restaurant_from_cart_service(token: str | None, restaurant_id: str) -> dict[str, Any]:
    rid = restaurant_id.strip().upper()
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        cart = conn.execute("SELECT id FROM carts WHERE user_id = ?", (user["id"],)).fetchone()
        if not cart:
            raise ServiceError(404, "Cart is empty")

        cursor = conn.execute(
            """
            DELETE FROM cart_items
            WHERE cart_id = ? AND dish_id IN (
                SELECT id FROM dishes WHERE UPPER(restaurant_id) = ?
            )
            """,
            (cart["id"], rid),
        )
        if cursor.rowcount == 0:
            raise ServiceError(404, f"No items from restaurant '{rid}' found in your cart")

        invalidate_user_confirmations(conn, user["id"])
        conn.commit()
        payload = _build_cart_payload(conn, user)
        payload["message"] = f"Removed {cursor.rowcount} item(s) from restaurant {rid}."
        return payload
    finally:
        conn.close()


def clear_cart_service(token: str | None) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        cart = conn.execute("SELECT id FROM carts WHERE user_id = ?", (user["id"],)).fetchone()
        if cart:
            conn.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart["id"],))
        invalidate_user_confirmations(conn, user["id"])
        conn.commit()
        payload = _build_cart_payload(conn, user)
        payload["message"] = "Cart cleared."
        return payload
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. Multi-Restaurant Order Preview, Atomic Split Place, Track, Cancel, History, Simulate
# ---------------------------------------------------------------------------

def preview_order_service(token: str | None) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        cart_data = _build_cart_payload(conn, user)
        items = cart_data["items"]
        if not items:
            raise ServiceError(400, "Cart is empty")

        # Validate every restaurant in cart is open
        closed_names = sorted({item["restaurant_name"] for item in items if not item["is_open"]})
        if closed_names:
            raise ServiceError(
                400,
                f"Cannot preview order: {', '.join(closed_names)} is currently closed and cannot accept orders.",
                {"code": "RESTAURANT_CLOSED", "closed_restaurants": closed_names},
            )

        # Re-validate dietary and allergen guardrails before preview
        if cart_data["safety_issues"]:
            raise ServiceError(
                400,
                "Cart violates your dietary or allergen safety settings: "
                + " ".join(cart_data["safety_issues"]),
                {"code": "SAFETY_GUARDRAIL_BLOCK", "issues": cart_data["safety_issues"]},
            )

        groups = cart_data["restaurant_groups"]
        order_count = len(groups)
        total = cart_data["total"]
        high_value = total > HIGH_VALUE_THRESHOLD

        # Invalidate older unused confirmations for this user so only the newest preview is valid
        invalidate_user_confirmations(conn, user["id"])

        confirmation_id = str(uuid.uuid4())
        checkout_group_id = f"CHK-{uuid.uuid4().hex[:10].upper()}"
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
        cart_hash = compute_cart_hash(items)

        snapshot = json.dumps(items)
        conn.execute(
            """
            INSERT INTO confirmations (
                id, user_id, cart_snapshot, expires_at, used,
                total, high_value, invalidated, cart_hash, created_at,
                checkout_group_id, order_count
            ) VALUES (?, ?, ?, ?, 0, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                confirmation_id,
                user["id"],
                snapshot,
                expires_at.isoformat(),
                total,
                int(high_value),
                cart_hash,
                now.isoformat(),
                checkout_group_id,
                order_count,
            ),
        )
        conn.commit()

        split_note = (
            f"This checkout will create {order_count} independent restaurant orders "
            f"(group {checkout_group_id}). "
            if order_count > 1
            else ""
        )
        msg = (
            f"{split_note}High-value checkout (overall total ₹{total:.0f} exceeds ₹{HIGH_VALUE_THRESHOLD:.0f}). "
            "Please review carefully and confirm explicitly twice before placing."
            if high_value
            else f"{split_note}Please review your order summary and explicitly confirm to place it."
        )

        return {
            "message": msg,
            "confirmation_id": confirmation_id,
            "checkout_group_id": checkout_group_id,
            "order_count": order_count,
            "is_multi_restaurant": order_count > 1,
            "planned_orders": groups,
            "restaurant_groups": groups,
            "expires_at": expires_at.isoformat(),
            "expires_in_seconds": CONFIRMATION_TTL_MINUTES * 60,
            "restaurant": cart_data["restaurant"],
            "items": items,
            "item_count": cart_data["item_count"],
            "total": total,
            "budget": cart_data["budget"],
            "budget_exceeded": cart_data["budget_exceeded"],
            "budget_warning": cart_data["budget_warning"],
            "high_value_warning": high_value,
            "high_value_threshold": HIGH_VALUE_THRESHOLD,
            "requires_confirmation": True,
            "requires_high_value_confirmation": high_value,
            "estimated_eta_minutes": cart_data["estimated_eta_minutes"],
            "delivery_address": user["address"] or f"{user['city'] or 'Default'} Address",
        }
    finally:
        conn.close()


def place_order_service(
    token: str | None,
    confirmation_id: str,
    confirm_high_value: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    if not confirmation_id or not confirmation_id.strip():
        raise ServiceError(400, "A valid confirmation_id from preview_order is required.")

    conn = get_connection()
    try:
        user = _require_user(conn, token)
        confirmation = conn.execute(
            """
            SELECT * FROM confirmations
            WHERE id = ? AND user_id = ?
            """,
            (confirmation_id.strip(), user["id"]),
        ).fetchone()

        if not confirmation:
            raise ServiceError(400, "Invalid confirmation ID or confirmation does not belong to this user.")

        if confirmation["used"]:
            raise ServiceError(400, "Confirmation ID has already been used. Please request a fresh preview.")

        if confirmation["invalidated"]:
            raise ServiceError(
                400,
                "This confirmation ID was invalidated because your cart changed. Please preview your order again.",
            )

        expires_at = datetime.fromisoformat(confirmation["expires_at"])
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise ServiceError(400, "Confirmation ID has expired. Please preview your order again.")

        # Verify current cart matches preview snapshot
        cart_data = _build_cart_payload(conn, user)
        current_hash = compute_cart_hash(cart_data["items"])
        expected_hash = confirmation["cart_hash"] if "cart_hash" in confirmation.keys() else ""
        if expected_hash and current_hash != expected_hash:
            conn.execute("UPDATE confirmations SET invalidated = 1 WHERE id = ?", (confirmation["id"],))
            conn.commit()
            raise ServiceError(
                400,
                "Your cart changed since the preview. Please preview your order again for a new confirmation ID.",
            )

        items = json.loads(confirmation["cart_snapshot"])
        if not items:
            raise ServiceError(400, "Order snapshot has no items.")

        # Group snapshot items by restaurant_id
        grouped_snapshot: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            grouped_snapshot.setdefault(item["restaurant_id"], []).append(item)

        # Re-verify every restaurant open status & every dish safety guardrail
        verified_restaurants: dict[str, Any] = {}
        safety_errors = []
        for rest_id, rest_items in grouped_snapshot.items():
            restaurant = conn.execute(
                "SELECT * FROM restaurants WHERE id = ?",
                (rest_id,),
            ).fetchone()
            if not restaurant or not restaurant["is_open"]:
                rname = rest_items[0].get("restaurant_name", rest_id)
                raise ServiceError(
                    400,
                    f"Restaurant '{rname}' is currently closed and cannot accept orders.",
                    {"code": "RESTAURANT_CLOSED", "restaurant_id": rest_id},
                )
            verified_restaurants[rest_id] = restaurant
            for item in rest_items:
                dish_row = conn.execute("SELECT * FROM dishes WHERE id = ?", (item["id"],)).fetchone()
                if not dish_row:
                    raise ServiceError(400, f"Dish '{item['id']}' is no longer available.")
                check = validate_dish_safety(dict(dish_row), user)
                if not check["safe"]:
                    safety_errors.extend(check["reasons"])

        if safety_errors:
            raise ServiceError(
                400,
                "Order blocked by safety guardrails: " + " ".join(safety_errors),
                {"code": "SAFETY_GUARDRAIL_BLOCK"},
            )

        total = round(sum(float(item["price"]) * int(item["quantity"]) for item in items), 2)

        # Mandatory double confirmation when overall checkout total exceeds ₹2,000
        if total > HIGH_VALUE_THRESHOLD and not confirm_high_value:
            raise ServiceError(
                400,
                f"Checkout total ₹{total:.0f} exceeds ₹{HIGH_VALUE_THRESHOLD:.0f}. "
                "Please confirm again explicitly (confirm_high_value=true) before placing.",
                {
                    "code": "HIGH_VALUE_CONFIRMATION_REQUIRED",
                    "total": total,
                    "threshold": HIGH_VALUE_THRESHOLD,
                    "confirmation_id": confirmation["id"],
                    "order_count": len(grouped_snapshot),
                },
            )

        checkout_group_id = (
            confirmation["checkout_group_id"]
            if "checkout_group_id" in confirmation.keys() and confirmation["checkout_group_id"]
            else f"CHK-{uuid.uuid4().hex[:10].upper()}"
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_notes = (notes or "").strip()[:300]

        conn.execute(
            """
            INSERT INTO checkout_groups (id, user_id, confirmation_id, total, order_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (checkout_group_id, user["id"], confirmation["id"], total, len(grouped_snapshot), now_iso),
        )

        created_orders: list[dict[str, Any]] = []
        for rest_id, rest_items in grouped_snapshot.items():
            restaurant = verified_restaurants[rest_id]
            order_total = round(sum(float(i["price"]) * int(i["quantity"]) for i in rest_items), 2)
            max_prep = max(int(i.get("prep_minutes", 15)) for i in rest_items)
            eta = estimate_eta_minutes(max_prep, restaurant["lat"], restaurant["lng"], user["city"] or restaurant["city"])
            delivery_address = user["address"] or f"{user['city'] or restaurant['city']} (Default Address)"

            cursor = conn.execute(
                """
                INSERT INTO orders (
                    user_id, status, total, restaurant_id, restaurant_name,
                    delivery_address, eta_minutes, created_at, updated_at,
                    confirmation_id, notes, checkout_group_id
                ) VALUES (?, 'PLACED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"],
                    order_total,
                    restaurant["id"],
                    restaurant["name"],
                    delivery_address,
                    eta,
                    now_iso,
                    now_iso,
                    confirmation["id"],
                    clean_notes,
                    checkout_group_id,
                ),
            )
            order_id = cursor.lastrowid

            for item in rest_items:
                conn.execute(
                    """
                    INSERT INTO order_items (
                        order_id, dish_id, quantity, price, dish_name, veg_type, spice_level
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        item["id"],
                        int(item["quantity"]),
                        float(item["price"]),
                        item.get("name", ""),
                        item.get("veg_type", "veg"),
                        int(item.get("spice_level", 1)),
                    ),
                )

            created_orders.append({
                "id": order_id,
                "order_id": order_id,
                "checkout_group_id": checkout_group_id,
                "status": "PLACED",
                "restaurant_id": restaurant["id"],
                "restaurant_name": restaurant["name"],
                "items": rest_items,
                "total": order_total,
                "eta_minutes": eta,
                "delivery_address": delivery_address,
                "created_at": now_iso,
            })

        conn.execute("UPDATE confirmations SET used = 1 WHERE id = ?", (confirmation["id"],))
        cart = conn.execute("SELECT id FROM carts WHERE user_id = ?", (user["id"],)).fetchone()
        if cart:
            conn.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart["id"],))

        conn.commit()
        first_order = created_orders[0]
        count = len(created_orders)
        return {
            "message": (
                f"Checkout successful! Created {count} independent restaurant orders."
                if count > 1
                else "Order placed successfully!"
            ),
            "checkout_group_id": checkout_group_id,
            "order_count": count,
            "is_multi_restaurant": count > 1,
            "order_ids": [o["order_id"] for o in created_orders],
            "orders": created_orders,
            # Backwards-compatible fields pointing to primary/first order + overall total
            "order_id": first_order["order_id"],
            "status": "PLACED",
            "restaurant_id": first_order["restaurant_id"],
            "restaurant_name": first_order["restaurant_name"],
            "items": items,
            "total": total,
            "eta_minutes": max(o["eta_minutes"] for o in created_orders),
            "delivery_address": first_order["delivery_address"],
            "created_at": now_iso,
        }
    except ServiceError:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise ServiceError(500, f"Unable to place order: {exc}")
    finally:
        conn.close()


def _format_order(conn, order_row) -> dict[str, Any]:
    items_rows = conn.execute(
        """
        SELECT oi.dish_id, oi.quantity, oi.price,
               COALESCE(NULLIF(oi.dish_name, ''), d.name) AS name,
               COALESCE(NULLIF(oi.veg_type, ''), d.veg_type) AS veg_type,
               COALESCE(oi.spice_level, d.spice_level) AS spice_level,
               ROUND(oi.price * oi.quantity, 2) AS subtotal,
               r.cuisine AS restaurant_cuisine
        FROM order_items oi
        LEFT JOIN dishes d ON d.id = oi.dish_id
        LEFT JOIN restaurants r ON r.id = d.restaurant_id
        WHERE oi.order_id = ?
        """,
        (order_row["id"],),
    ).fetchall()

    items = [
        {
            "dish_id": r["dish_id"],
            "name": r["name"],
            "quantity": int(r["quantity"]),
            "price": round(float(r["price"]), 2),
            "subtotal": round(float(r["subtotal"]), 2),
            "veg_type": r["veg_type"] or "veg",
            "spice_level": int(r["spice_level"] or 1),
            "image_url": get_dish_image(r["dish_id"], r["name"] or "", r["restaurant_cuisine"]),
        }
        for r in items_rows
    ]

    status = order_row["status"]
    cancelled = status == "CANCELLED"
    current_idx = ORDER_STAGES.index(status) if status in ORDER_STAGES else -1
    timeline = [
        {
            "stage": stage,
            "completed": (not cancelled) and idx < current_idx,
            "active": (not cancelled) and idx == current_idx,
        }
        for idx, stage in enumerate(ORDER_STAGES)
    ]

    group_id = order_row["checkout_group_id"] if "checkout_group_id" in order_row.keys() else None
    return {
        "id": order_row["id"],
        "order_id": order_row["id"],
        "checkout_group_id": group_id,
        "status": status,
        "total": round(float(order_row["total"]), 2),
        "restaurant_id": order_row["restaurant_id"],
        "restaurant_name": order_row["restaurant_name"],
        "delivery_address": order_row["delivery_address"] or "",
        "eta_minutes": order_row["eta_minutes"],
        "notes": order_row["notes"] or "",
        "created_at": order_row["created_at"],
        "updated_at": order_row["updated_at"] or order_row["created_at"],
        "cancelled_reason": order_row["cancelled_reason"] if "cancelled_reason" in order_row.keys() else None,
        "can_cancel": status in CANCELLABLE_STAGES,
        "can_simulate": status in ORDER_STAGES and status != "DELIVERED",
        "items": items,
        "timeline": timeline,
    }


def track_order_service(token: str | None, order_id: int) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user["id"]),
        ).fetchone()
        if not order:
            raise ServiceError(404, f"Order #{order_id} not found")
        return _format_order(conn, order)
    finally:
        conn.close()


def cancel_order_service(token: str | None, order_id: int, reason: str = "") -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user["id"]),
        ).fetchone()
        if not order:
            raise ServiceError(404, f"Order #{order_id} not found")

        if order["status"] == "CANCELLED":
            raise ServiceError(400, f"Order #{order_id} is already cancelled.")
        if order["status"] not in CANCELLABLE_STAGES:
            raise ServiceError(
                400,
                f"Order #{order_id} cannot be cancelled because it is already {order['status']}.",
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE orders
            SET status = 'CANCELLED', updated_at = ?, cancelled_reason = ?
            WHERE id = ? AND user_id = ?
            """,
            (now_iso, (reason or "Cancelled by user").strip()[:200], order_id, user["id"]),
        )
        conn.commit()
        return {
            "message": f"Order #{order_id} cancelled successfully.",
            "order_id": order_id,
            "status": "CANCELLED",
            "updated_at": now_iso,
        }
    finally:
        conn.close()


def simulate_order_service(token: str | None, order_id: int) -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user["id"]),
        ).fetchone()
        if not order:
            raise ServiceError(404, f"Order #{order_id} not found")

        current_status = order["status"]
        if current_status == "CANCELLED":
            raise ServiceError(400, "Cancelled order cannot progress.")
        if current_status == "DELIVERED":
            return {
                "order_id": order_id,
                "previous_status": "DELIVERED",
                "status": "DELIVERED",
                "message": "Order already delivered.",
            }
        if current_status not in ORDER_STAGES:
            raise ServiceError(400, f"Invalid order state: {current_status}")

        next_status = ORDER_STAGES[ORDER_STAGES.index(current_status) + 1]
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (next_status, now_iso, order_id, user["id"]),
        )
        conn.commit()
        return {
            "order_id": order_id,
            "previous_status": current_status,
            "status": next_status,
            "updated_at": now_iso,
        }
    finally:
        conn.close()


def order_history_service(token: str | None, status_filter: str = "all") -> dict[str, Any]:
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
            (user["id"],),
        ).fetchall()
        all_orders = [_format_order(conn, row) for row in rows]

        active_stages = {"PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"}
        summary = {
            "total": len(all_orders),
            "active": sum(1 for o in all_orders if o["status"] in active_stages),
            "completed": sum(1 for o in all_orders if o["status"] == "DELIVERED"),
            "cancelled": sum(1 for o in all_orders if o["status"] == "CANCELLED"),
        }

        filt = (status_filter or "all").strip().lower()
        if filt == "active":
            orders = [o for o in all_orders if o["status"] in active_stages]
        elif filt == "completed":
            orders = [o for o in all_orders if o["status"] == "DELIVERED"]
        elif filt == "cancelled":
            orders = [o for o in all_orders if o["status"] == "CANCELLED"]
        else:
            orders = all_orders

        return {
            "count": len(orders),
            "filter": filt,
            "summary": summary,
            "orders": orders,
        }
    finally:
        conn.close()


def reorder_service(token: str | None, order_id: int) -> dict[str, Any]:
    """Re-add all safe items from a previous order into the cart (creating a fresh order on checkout)."""
    conn = get_connection()
    try:
        user = _require_user(conn, token)
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user["id"]),
        ).fetchone()
        if not order:
            raise ServiceError(404, f"Order #{order_id} not found")
        items = conn.execute(
            "SELECT dish_id, quantity FROM order_items WHERE order_id = ?",
            (order_id,),
        ).fetchall()
        if not items:
            raise ServiceError(400, f"Order #{order_id} has no items to reorder")
    finally:
        conn.close()

    added_count = 0
    errors = []
    last_cart = None
    for row in items:
        try:
            last_cart = add_to_cart_service(token, row["dish_id"], int(row["quantity"]), replace_cart=False)
            added_count += int(row["quantity"])
        except ServiceError as exc:
            errors.append(exc.message)

    if added_count == 0:
        raise ServiceError(400, "Could not reorder items: " + "; ".join(errors))

    last_cart["reordered_from_order_id"] = order_id
    last_cart["reorder_warnings"] = errors
    last_cart["message"] = f"Added {added_count} item(s) from Order #{order_id} to your cart."
    return last_cart
