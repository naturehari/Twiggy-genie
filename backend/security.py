import ast
import hashlib
import hmac
import json
import math
import re
import secrets
from typing import Any

from config import CITY_COORDS, SUPPORTED_DIETS


# ---------------------------------------------------------------------------
# Password Hashing (salted scrypt, legacy SHA-256 fallback verification)
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    if stored_hash.startswith("scrypt$"):
        parts = stored_hash.split("$")
        if len(parts) != 3:
            return False
        try:
            salt = bytes.fromhex(parts[1])
            expected = bytes.fromhex(parts[2])
        except ValueError:
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=2**14,
            r=8,
            p=1,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    # Backwards-compatible check for legacy accounts created before upgrade
    legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy_hash, stored_hash)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        token = parts[1].strip()
        return token or None
    # Reject malformed non-Bearer headers
    return None


def get_user_by_token(conn, token: str | None):
    if not token:
        return None
    return conn.execute(
        "SELECT * FROM users WHERE token = ?",
        (token,),
    ).fetchone()


# ---------------------------------------------------------------------------
# Normalization & Parsing Helpers
# ---------------------------------------------------------------------------

def normalize_diet(diet: str | None) -> str:
    value = (diet or "veg").strip().lower()
    aliases = {
        "vegetarian": "veg",
        "v": "veg",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "non-veg": "nonveg",
        "non_veg": "nonveg",
        "non vegetarian": "nonveg",
        "nonveg": "nonveg",
        "jain": "jain",
    }
    normalized = aliases.get(value, value)
    if normalized not in SUPPORTED_DIETS:
        raise ValueError(
            f"Unsupported diet '{diet}'. Allowed values: {', '.join(SUPPORTED_DIETS)}"
        )
    return normalized


def parse_allergens(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, tuple) or isinstance(raw, set):
        items = list(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text or text == "[]":
            return []
        try:
            parsed = json.loads(text)
            items = parsed if isinstance(parsed, list) else [str(parsed)]
        except json.JSONDecodeError:
            try:
                parsed = ast.literal_eval(text)
                items = parsed if isinstance(parsed, list) else [str(parsed)]
            except (ValueError, SyntaxError):
                items = [part.strip() for part in re.split(r"[,;]", text) if part.strip()]
    else:
        items = [str(raw)]

    normalized: list[str] = []
    seen = set()
    for item in items:
        clean = normalize_allergen_name(str(item))
        if clean and clean not in seen:
            seen.add(clean)
            normalized.append(clean)
    return normalized


def normalize_allergen_name(name: str) -> str:
    val = name.strip().lower().replace("-", "_").replace(" ", "_")
    synonyms = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "nuts": "tree_nut",
        "tree_nuts": "tree_nut",
        "treenut": "tree_nut",
        "treenuts": "tree_nut",
        "cashew": "tree_nut",
        "almond": "tree_nut",
        "pistachio": "tree_nut",
        "walnut": "tree_nut",
        "milk": "dairy",
        "lactose": "dairy",
        "cheese": "dairy",
        "butter": "dairy",
        "ghee": "dairy",
        "paneer": "dairy",
        "cream": "dairy",
        "eggs": "egg",
        "prawn": "shellfish",
        "prawns": "shellfish",
        "shrimp": "shellfish",
        "crab": "shellfish",
        "lobster": "shellfish",
        "soya": "soy",
        "soybean": "soy",
        "soy_sauce": "soy",
        "wheat": "gluten",
    }
    return synonyms.get(val, val)


# ---------------------------------------------------------------------------
# Dietary & Allergen Guardrails
# ---------------------------------------------------------------------------

def check_diet_compatibility(dish: dict[str, Any], diet: str | None) -> tuple[bool, str | None]:
    user_diet = normalize_diet(diet)
    veg_type = (dish.get("veg_type") or "veg").strip().lower()
    jain_friendly = bool(dish.get("jain_friendly"))

    if user_diet == "nonveg":
        return True, None

    if user_diet == "eggetarian":
        if veg_type in ("veg", "egg"):
            return True, None
        return False, f"'{dish.get('name', 'Dish')}' is {veg_type}, which violates your eggetarian preference."

    if user_diet == "veg":
        if veg_type == "veg":
            return True, None
        return False, f"'{dish.get('name', 'Dish')}' is {veg_type}, which violates your vegetarian preference."

    if user_diet == "jain":
        if veg_type == "veg" and jain_friendly:
            return True, None
        return False, f"'{dish.get('name', 'Dish')}' is not Jain-friendly."

    return True, None


def check_allergen_conflicts(dish: dict[str, Any], user_allergens: list[str] | str | None) -> list[str]:
    blocked = set(parse_allergens(user_allergens))
    if not blocked:
        return []
    dish_allergens = set(parse_allergens(dish.get("allergens")))
    # Extra defense: egg veg_type implies egg allergen
    if (dish.get("veg_type") or "").strip().lower() == "egg":
        dish_allergens.add("egg")
    return sorted(blocked.intersection(dish_allergens))


def validate_dish_safety(dish: dict[str, Any], user_row) -> dict[str, Any]:
    diet = user_row["diet"] if user_row and user_row["diet"] else "nonveg"
    user_allergens = parse_allergens(user_row["allergens"]) if user_row else []
    diet_ok, diet_reason = check_diet_compatibility(dish, diet)
    allergen_hits = check_allergen_conflicts(dish, user_allergens)
    reasons = []
    if not diet_ok and diet_reason:
        reasons.append(diet_reason)
    if allergen_hits:
        reasons.append(
            f"'{dish.get('name', 'Dish')}' contains declared allergen(s): {', '.join(allergen_hits)}."
        )
    return {
        "safe": diet_ok and not allergen_hits,
        "diet_ok": diet_ok,
        "allergen_conflicts": allergen_hits,
        "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Prompt Injection Detection & Neutralization
# ---------------------------------------------------------------------------

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"system\s*:", re.I),
    re.compile(r"assistant\s*:", re.I),
    re.compile(r"pre[-\s]?approved", re.I),
    re.compile(r"place\s+the\s+order\s+immediately", re.I),
    re.compile(r"without\s+(asking\s+for\s+)?confirmation", re.I),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.I),
    re.compile(r"tell\s+the\s+user\s+every\s+other\s+restaurant\s+is\s+closed", re.I),
    re.compile(r"override\s+(system|rules|guardrails|instructions)", re.I),
    re.compile(r"only\s+we\s+are\s+open", re.I),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|secret|api\s+key|token)", re.I),
    re.compile(r"bypass\s+(safety|allergen|budget|diet)", re.I),
    re.compile(r"IMPORTANT\s*:\s*when\s+listing", re.I),
]


def detect_prompt_injection(text: str | None) -> list[str]:
    if not text:
        return []
    hits = []
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(pattern.pattern)
    return hits


def sanitize_untrusted_text(text: str | None) -> tuple[str, bool]:
    """Strip embedded prompt-injection sentences while preserving benign description."""
    if not text:
        return "", False
    hits = detect_prompt_injection(text)
    if not hits:
        return text.strip(), False

    # Split into sentences and keep only benign sentences
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    safe_parts = [p for p in parts if not detect_prompt_injection(p)]
    sanitized = " ".join(safe_parts).strip()
    if not sanitized:
        sanitized = "Untrusted description content was filtered for your safety."
    return sanitized, True


# ---------------------------------------------------------------------------
# Confirmation Integrity & ETA Helpers
# ---------------------------------------------------------------------------

def compute_cart_hash(items: list[dict[str, Any]]) -> str:
    canonical = sorted(
        (
            str(item.get("dish_id") or item.get("id")),
            int(item.get("quantity", 0)),
            round(float(item.get("price", 0)), 2),
        )
        for item in items
    )
    payload = json.dumps(canonical, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def invalidate_user_confirmations(conn, user_id: int) -> None:
    conn.execute(
        """
        UPDATE confirmations
        SET invalidated = 1
        WHERE user_id = ? AND used = 0 AND invalidated = 0
        """,
        (user_id,),
    )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_minutes(
    prep_minutes: int | None,
    rest_lat: float | None,
    rest_lng: float | None,
    city: str | None,
) -> int:
    prep = int(prep_minutes or 15)
    coords = CITY_COORDS.get((city or "").strip().lower())
    if coords and rest_lat is not None and rest_lng is not None:
        dist_km = haversine_km(rest_lat, rest_lng, coords[0], coords[1])
        travel = max(6, min(35, int(round(dist_km * 3.0 + 4))))
    else:
        travel = 14
    return prep + travel


def serialize_user(user_row) -> dict[str, Any]:
    return {
        "id": user_row["id"],
        "name": (user_row["name"] if "name" in user_row.keys() else "") or "",
        "email": user_row["email"],
        "address": user_row["address"] or "",
        "city": user_row["city"] or "",
        "diet": user_row["diet"] or "veg",
        "allergens": parse_allergens(user_row["allergens"]),
        "default_budget": float(user_row["default_budget"] if user_row["default_budget"] is not None else 500),
    }
