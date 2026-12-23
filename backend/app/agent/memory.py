"""Per-user multi-turn conversation memory and past-order preference memory."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.commerce import Order
from app.models.conversation import Conversation, Message
from app.services.exceptions import NotFoundError


def get_or_create_conversation(
    db: Session,
    user_id: str,
    conversation_id: Optional[str] = None,
    *,
    initial_title: str = "New Chat",
) -> Conversation:
    """Fetch an owned conversation or create a new one isolated strictly to user_id."""
    if conversation_id:
        conv = db.scalar(
            select(Conversation)
            .options(joinedload(Conversation.messages))
            .where(
                Conversation.id == conversation_id.strip(),
                Conversation.user_id == user_id,
            )
        )
        if conv is None:
            raise NotFoundError("Conversation not found", code="CONVERSATION_NOT_FOUND")
        return conv

    conv = Conversation(
        user_id=user_id,
        title=initial_title.strip()[:200] or "New Chat",
        context_state={},
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_user_conversations(db: Session, user_id: str) -> List[Conversation]:
    """List only the authenticated user's conversations, newest first."""
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        ).all()
    )


def append_message(
    db: Session,
    conversation_id: str,
    *,
    role: str,
    content: str,
    tool_name: Optional[str] = None,
    tool_payload: Optional[Dict[str, Any]] = None,
) -> Message:
    """Persist a conversation message (user, assistant, tool, or system)."""
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        tool_name=tool_name,
        tool_payload=tool_payload,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def update_conversation_state(
    db: Session,
    conversation: Conversation,
    updates: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge context state updates cleanly and persist to DB."""
    state = dict(conversation.context_state or {})
    state.update(updates)
    conversation.context_state = state
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return state


def get_recent_dialogue_history(
    db: Session,
    conversation_id: str,
    *,
    limit: int = 20,
) -> List[Message]:
    """Load recent user/assistant messages for multi-turn LLM context retention."""
    rows = list(
        db.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.role.in_(("user", "assistant")),
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
        ).all()
    )
    rows.reverse()
    return rows


def get_user_preference_memory(db: Session, user_id: str) -> Dict[str, Any]:
    """Summarize favorite restaurant & dishes strictly from THIS user's own past orders."""
    orders = list(
        db.scalars(
            select(Order)
            .options(joinedload(Order.restaurant), joinedload(Order.items))
            .where(
                Order.user_id == user_id,
                Order.status != "CANCELLED",
            )
            .order_by(Order.created_at.desc())
            .limit(25)
        ).unique().all()
    )
    if not orders:
        return {"favorite_restaurant": None, "usual_dishes": [], "past_order_count": 0}

    rest_counts: Counter[str] = Counter()
    rest_names: Dict[str, str] = {}
    dish_counts: Counter[str] = Counter()
    dish_meta: Dict[str, Dict[str, Any]] = {}

    for order in orders:
        rest_counts[order.restaurant_id] += 1
        rest_names[order.restaurant_id] = (
            order.restaurant.name if order.restaurant else order.restaurant_id
        )
        for item in order.items:
            dish_counts[item.dish_id] += item.quantity
            dish_meta[item.dish_id] = {
                "dish_id": item.dish_id,
                "name": item.dish_name_snapshot,
                "restaurant_id": order.restaurant_id,
                "restaurant_name": rest_names[order.restaurant_id],
            }

    fav_rest_id, fav_count = rest_counts.most_common(1)[0]
    usual_dishes = [
        {**dish_meta[did], "count": cnt}
        for did, cnt in dish_counts.most_common(5)
    ]

    return {
        "past_order_count": len(orders),
        "favorite_restaurant": {
            "id": fav_rest_id,
            "name": rest_names[fav_rest_id],
            "order_count": fav_count,
        },
        "usual_dishes": usual_dishes,
    }
