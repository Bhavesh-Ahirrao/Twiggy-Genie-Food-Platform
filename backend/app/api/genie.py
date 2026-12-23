"""Genie AI chat, SSE streaming, conversation history, and preference memory routes."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.genie import GenieAgent
from app.agent.memory import (
    get_or_create_conversation,
    get_user_preference_memory,
    list_user_conversations,
)
from app.agent.providers.base import LLMProviderError
from app.api.deps import get_current_user_context
from app.db.session import get_db
from app.services.auth_service import UserContext

router = APIRouter(prefix="/api/genie", tags=["Genie AI Agent"])
_bearer_scheme = HTTPBearer(auto_error=False)


class GenieChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = Field(default=None)


class GenieChatResponse(BaseModel):
    conversation_id: str
    reply: str
    tool_trace: List[Dict[str, Any]]
    pending_confirmation: Optional[Dict[str, Any]]
    active_order_id: Optional[str]
    usage: Dict[str, Any]
    latency_ms: int


def _extract_raw_token(credentials: Optional[HTTPAuthorizationCredentials]) -> str:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token",
        )
    return credentials.credentials


def get_genie_agent() -> GenieAgent:
    """Dependency factory allowing test overrides without touching routes."""
    return GenieAgent()


@router.post("/chat", response_model=GenieChatResponse)
async def chat_with_genie(
    payload: GenieChatRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
    agent: GenieAgent = Depends(get_genie_agent),
) -> GenieChatResponse:
    """Send a natural-language turn to Genie (executes real /mcp tools via Bearer token)."""
    raw_token = _extract_raw_token(credentials)
    try:
        result = await agent.run_turn(
            db,
            user_context=user_context,
            bearer_token=raw_token,
            message=payload.message,
            conversation_id=payload.conversation_id,
        )
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return GenieChatResponse(
        conversation_id=result.conversation_id,
        reply=result.reply,
        tool_trace=result.tool_trace,
        pending_confirmation=result.pending_confirmation,
        active_order_id=result.active_order_id,
        usage=result.usage,
        latency_ms=result.latency_ms,
    )


@router.post("/chat/stream")
async def stream_chat_with_genie(
    payload: GenieChatRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
    agent: GenieAgent = Depends(get_genie_agent),
) -> StreamingResponse:
    """Stream readable tool traces, response deltas, and completion metadata over SSE."""
    raw_token = _extract_raw_token(credentials)

    async def _event_stream():
        try:
            async for event in agent.stream_turn(
                db,
                user_context=user_context,
                bearer_token=raw_token,
                message=payload.message,
                conversation_id=payload.conversation_id,
            ):
                yield f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
        except LLMProviderError as exc:
            err_data = json.dumps({"error": str(exc)}, ensure_ascii=False)
            yield f"event: error\ndata: {err_data}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


@router.get("/conversations")
def list_conversations(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List only the authenticated user's conversation threads."""
    convs = list_user_conversations(db, user_context.user_id)
    return [
        {
            "id": c.id,
            "title": c.title,
            "updated_at": c.updated_at.isoformat(),
            "created_at": c.created_at.isoformat(),
        }
        for c in convs
    ]


@router.get("/conversations/{conversation_id}")
def read_conversation(
    conversation_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return full message history for one conversation owned by the authenticated user."""
    conv = get_or_create_conversation(db, user_context.user_id, conversation_id)
    return {
        "id": conv.id,
        "title": conv.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_name": m.tool_name,
                "created_at": m.created_at.isoformat(),
            }
            for m in conv.messages
            if m.role in ("user", "assistant")
        ],
    }


@router.get("/preferences")
def read_preference_memory(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return past-order preference memory computed strictly from the user's own orders."""
    return get_user_preference_memory(db, user_context.user_id)
