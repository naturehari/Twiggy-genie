import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from database import get_connection
from security import generate_token, hash_password, normalize_allergen_name, normalize_diet

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = Field(default=500, gt=0, le=100000)


@router.post("/token")
def create_eval_token(data: EvalTokenRequest):
    """Create a fresh isolated user profile for automated evaluation and return its bearer token."""
    try:
        diet = normalize_diet(data.diet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    clean_allergens = sorted({normalize_allergen_name(str(a)) for a in data.allergens if str(a).strip()})
    token = generate_token()
    unique_id = uuid.uuid4().hex[:12]
    email = f"eval-{unique_id}@twiggy.local"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO users (
                email, password_hash, name, address, diet, allergens,
                city, default_budget, token, created_at, is_eval
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                email,
                hash_password(uuid.uuid4().hex),
                f"Eval User ({diet})",
                f"Evaluation Hub, {data.city.strip()}",
                diet,
                json.dumps(clean_allergens),
                data.city.strip() or "Bengaluru",
                float(data.budget),
                token,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {"token": token}
