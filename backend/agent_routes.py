from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent_engine import (
    clear_chat_history,
    get_chat_history,
    run_chat_turn,
    stream_chat_events,
)
from security import extract_bearer_token
from services import ServiceError

router = APIRouter(prefix="/api/chat", tags=["Genie AI Agent"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(default="default", max_length=80)


@router.post("/message")
def chat_message(
    data: ChatRequest,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")
    try:
        return run_chat_turn(token=token, message=data.message, session_id=data.session_id)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/stream")
async def chat_stream(
    data: ChatRequest,
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")

    return StreamingResponse(
        stream_chat_events(token=token, message=data.message, session_id=data.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/history")
def chat_history(
    session_id: str = Query(default="default"),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")
    try:
        messages = get_chat_history(token=token, session_id=session_id)
        return {"session_id": session_id, "count": len(messages), "messages": messages}
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/history")
def delete_chat_history(
    session_id: str = Query(default="default"),
    authorization: str | None = Header(default=None),
):
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")
    try:
        return clear_chat_history(token=token, session_id=session_id)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
