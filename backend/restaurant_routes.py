from fastapi import APIRouter, Header, HTTPException, Query

from config import SUPPORTED_ALLERGENS, SUPPORTED_DIETS
from database import get_connection
from media import get_all_cuisine_cards
from security import extract_bearer_token, parse_allergens
from services import ServiceError, get_menu_service, search_restaurants_service

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


@router.get("/meta")
def get_metadata():
    conn = get_connection()
    try:
        cities = [
            row[0]
            for row in conn.execute("SELECT DISTINCT city FROM restaurants ORDER BY city").fetchall()
        ]
        restaurant_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        open_count = conn.execute("SELECT COUNT(*) FROM restaurants WHERE is_open = 1").fetchone()[0]
        dish_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
        price_bounds = conn.execute("SELECT MIN(price), MAX(price) FROM dishes").fetchone()
    finally:
        conn.close()

    return {
        "cities": cities,
        "cuisines": get_all_cuisine_cards(),
        "diets": list(SUPPORTED_DIETS),
        "allergens": list(SUPPORTED_ALLERGENS),
        "stats": {
            "total_restaurants": restaurant_count,
            "open_restaurants": open_count,
            "total_dishes": dish_count,
            "min_price": round(float(price_bounds[0] or 0), 0),
            "max_price": round(float(price_bounds[1] or 0), 0),
        },
    }


@router.get("/")
def search_restaurants(
    city: str | None = Query(default=None, description="City name (e.g. Bengaluru, Chennai, Mumbai)"),
    cuisine: str | None = Query(default=None, description="Cuisine filter"),
    q: str | None = Query(default=None, description="Search keyword for restaurant, cuisine, or dish"),
    diet: str | None = Query(default=None, description="veg, jain, eggetarian, or nonveg"),
    veg_only: bool = Query(default=False, description="Only restaurants with vegetarian options"),
    jain_only: bool = Query(default=False, description="Only restaurants with Jain-friendly dishes"),
    max_price: float | None = Query(default=None, gt=0, description="Max dish price filter (INR)"),
    min_rating: float | None = Query(default=None, ge=0, le=5, description="Minimum restaurant rating"),
    price_band: int | None = Query(default=None, ge=1, le=4, description="Maximum price band (1-4)"),
    open_only: bool = Query(default=False, description="Exclude closed restaurants"),
    exclude_allergens: str | None = Query(default=None, description="Comma-separated allergens to exclude"),
    max_eta: int | None = Query(default=None, gt=0, description="Max estimated ETA in minutes"),
    sort: str = Query(default="rating", description="rating | price_asc | price_desc | eta"),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    allergens = parse_allergens(exclude_allergens) if exclude_allergens else None
    try:
        return search_restaurants_service(
            city=city,
            cuisine=cuisine,
            q=q,
            diet=diet,
            veg_only=veg_only,
            jain_only=jain_only,
            max_price=max_price,
            min_rating=min_rating,
            price_band=price_band,
            open_only=open_only,
            exclude_allergens=allergens,
            max_eta=max_eta,
            sort=sort,
            token=token,
        )
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{restaurant_id}")
def get_restaurant(
    restaurant_id: str,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        data = get_menu_service(restaurant_id=restaurant_id, token=token)
        return {
            "restaurant": data["restaurant"],
            "menu_count": data["menu_count"],
        }
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    diet: str | None = Query(default=None),
    jain_only: bool = Query(default=False),
    exclude_allergens: str | None = Query(default=None),
    max_price: float | None = Query(default=None, gt=0),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    q: str | None = Query(default=None),
    safe_only: bool = Query(default=False, description="Filter dishes using authenticated user profile"),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    allergens = parse_allergens(exclude_allergens) if exclude_allergens else None
    try:
        return get_menu_service(
            restaurant_id=restaurant_id,
            diet=diet,
            exclude_allergens=allergens,
            max_price=max_price,
            max_spice=max_spice,
            jain_only=jain_only,
            q=q,
            safe_only=safe_only,
            token=token,
        )
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
