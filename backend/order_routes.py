from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from security import extract_bearer_token
from services import (
    ServiceError,
    cancel_order_service,
    order_history_service,
    place_order_service,
    preview_order_service,
    reorder_service,
    simulate_order_service,
    track_order_service,
)

router = APIRouter(prefix="/api/orders", tags=["Orders"])


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=1)
    confirm_high_value: bool = False
    notes: str = ""


class CancelOrderRequest(BaseModel):
    reason: str = ""


def _handle_service_error(exc: ServiceError):
    if exc.details:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, **exc.details},
        )
    raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/preview")
def preview_order(authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return preview_order_service(token=token)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.post("/place")
def place_order(
    data: PlaceOrderRequest,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return place_order_service(
            token=token,
            confirmation_id=data.confirmation_id,
            confirm_high_value=data.confirm_high_value,
            notes=data.notes,
        )
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.get("/")
@router.get("/history")
def order_history(
    status: str = Query(default="all", description="all | active | completed | cancelled"),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return order_history_service(token=token, status_filter=status)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.post("/{order_id}/reorder")
def reorder(
    order_id: int,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return reorder_service(token=token, order_id=order_id)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.get("/{order_id}/track")
def track_order(
    order_id: int,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return track_order_service(token=token, order_id=order_id)
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int,
    body: CancelOrderRequest | None = None,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return cancel_order_service(
            token=token,
            order_id=order_id,
            reason=body.reason if body else "",
        )
    except ServiceError as exc:
        return _handle_service_error(exc)


@router.post("/{order_id}/simulate")
def simulate_order(
    order_id: int,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    try:
        return simulate_order_service(token=token, order_id=order_id)
    except ServiceError as exc:
        return _handle_service_error(exc)
