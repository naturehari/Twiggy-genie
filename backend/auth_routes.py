import json
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from database import get_connection
from security import (
    extract_bearer_token,
    generate_token,
    get_user_by_token,
    hash_password,
    normalize_allergen_name,
    normalize_diet,
    serialize_user,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication & Profile"])


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = ""
    city: str = Field(..., min_length=2, max_length=60)
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    address: str = ""
    default_budget: float = Field(default=500, gt=0, le=100000)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    address: str | None = None
    city: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: float | None = Field(default=None, gt=0, le=100000)


def _normalize_allergen_list(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    seen = set()
    out = []
    for a in allergens:
        clean = normalize_allergen_name(str(a))
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _require_auth_user(conn, authorization: str | None):
    token = extract_bearer_token(authorization)
    user = get_user_by_token(conn, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")
    return user


@router.post("/signup")
def signup(data: SignupRequest):
    email = data.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address")

    try:
        diet = normalize_diet(data.diet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    allergens = _normalize_allergen_list(data.allergens)

    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = LOWER(?)",
            (email,),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Email already registered")

        token = generate_token()
        now_iso = datetime.now(timezone.utc).isoformat()
        cursor = conn.execute(
            """
            INSERT INTO users (
                email, password_hash, name, address, diet, allergens,
                city, default_budget, token, created_at, is_eval
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                email,
                hash_password(data.password),
                (data.name or email.split("@")[0]).strip()[:80],
                data.address.strip()[:250],
                diet,
                json.dumps(allergens),
                data.city.strip(),
                float(data.default_budget),
                token,
                now_iso,
            ),
        )
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return {
            "message": "Signup successful",
            "token": token,
            "user": serialize_user(user),
        }
    finally:
        conn.close()


@router.post("/login")
def login(data: LoginRequest):
    email = data.email.strip().lower()
    conn = get_connection()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)",
            (email,),
        ).fetchone()
        if not user or not verify_password(data.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        # Ensure token exists & transparently upgrade legacy SHA-256 hash to scrypt
        token = user["token"] or generate_token()
        if not user["password_hash"].startswith("scrypt$") or not user["token"]:
            conn.execute(
                "UPDATE users SET password_hash = ?, token = ? WHERE id = ?",
                (hash_password(data.password), token, user["id"]),
            )
            conn.commit()
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

        return {
            "message": "Login successful",
            "token": token,
            "user": serialize_user(user),
        }
    finally:
        conn.close()


@router.get("/me")
@router.get("/profile")
def get_profile(authorization: str | None = Header(default=None)):
    conn = get_connection()
    try:
        user = _require_auth_user(conn, authorization)
        return {"user": serialize_user(user)}
    finally:
        conn.close()


@router.put("/profile")
@router.patch("/profile")
def update_profile(
    data: ProfileUpdateRequest,
    authorization: str | None = Header(default=None),
):
    conn = get_connection()
    try:
        user = _require_auth_user(conn, authorization)
        updates: dict[str, object] = {}

        if data.name is not None:
            updates["name"] = data.name.strip()[:80]
        if data.address is not None:
            updates["address"] = data.address.strip()[:250]
        if data.city is not None:
            if not data.city.strip():
                raise HTTPException(status_code=400, detail="City cannot be empty")
            updates["city"] = data.city.strip()
        if data.diet is not None:
            try:
                updates["diet"] = normalize_diet(data.diet)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        if data.allergens is not None:
            updates["allergens"] = json.dumps(_normalize_allergen_list(data.allergens))
        if data.default_budget is not None:
            updates["default_budget"] = float(data.default_budget)

        if updates:
            set_clause = ", ".join(f"{col} = ?" for col in updates)
            params = list(updates.values()) + [user["id"]]
            conn.execute(f"UPDATE users SET {set_clause} WHERE id = ?", params)
            conn.commit()

        refreshed = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "message": "Profile updated successfully",
            "user": serialize_user(refreshed),
        }
    finally:
        conn.close()


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)):
    conn = get_connection()
    try:
        user = _require_auth_user(conn, authorization)
        # Rotate token so old token is immediately revoked
        conn.execute(
            "UPDATE users SET token = ? WHERE id = ?",
            (generate_token(), user["id"]),
        )
        conn.commit()
        return {"message": "Logged out successfully"}
    finally:
        conn.close()
