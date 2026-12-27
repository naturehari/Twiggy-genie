from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from security import extract_bearer_token
from services import (
    ServiceError,
    add_to_cart_service,
    clear_cart_service,
    remove_cart_item_service,
    remove_restaurant_from_cart_service,
    update_cart_item_service,
    view_cart_service,
)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


class CartItemRequest(BaseModel):
    dish_id: str = Field(..., min_length=1)
    quantity: int = Field(default=1, gt=0, le=50)
    replace_cart: bool = False


class UpdateCartQtyRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)


def _handle_service_error(exc: ServiceError):
    if exc.details:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, **exc.details},
        )
    raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/add")
def add_to_cart(
    data: CartItemRequest,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return add_to_cart_service(
            token=token,
            dish_id=data.dish_id,
            quantity=data.quantity,
            replace_cart=data.replace_cart,
        )
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.get("/")
def view_cart(authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return view_cart_service(token=token)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.put("/item/{dish_id}")
@router.patch("/item/{dish_id}")
def update_cart_item(
    dish_id: str,
    data: UpdateCartQtyRequest,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return update_cart_item_service(token=token, dish_id=dish_id, quantity=data.quantity)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.delete("/item/{dish_id}")
def remove_cart_item(
    dish_id: str,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return remove_cart_item_service(token=token, dish_id=dish_id)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.delete("/restaurant/{restaurant_id}")
def remove_restaurant_from_cart(
    restaurant_id: str,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return remove_restaurant_from_cart_service(token=token, restaurant_id=restaurant_id)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.delete("/clear")
def clear_cart(authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return clear_cart_service(token=token)
    except ServiceError as exc:
        return _handle_service_error(exc)
