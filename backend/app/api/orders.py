"""Authenticated order preview, placement, tracking, cancellation, and simulator routes."""

import asyncio
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_context
from app.db.session import get_db, get_session_factory
from app.schemas.commerce import (
    OrderCancelRequest,
    OrderItemResponse,
    OrderPreviewItemResponse,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
)
from app.services.auth_service import UserContext
from app.services.order_service import (
    OrderView,
    cancel_order,
    get_order,
    list_orders,
    place_order,
    preview_order,
)
from app.services.order_simulator import advance_order_status

router = APIRouter(prefix="/api/orders", tags=["Orders"])


def _to_order_response(view: OrderView) -> OrderResponse:
    return OrderResponse(
        id=view.id,
        user_id=view.user_id,
        restaurant_id=view.restaurant_id,
        restaurant_name=view.restaurant_name,
        status=view.status,
        subtotal=view.subtotal,
        delivery_fee=view.delivery_fee,
        tax=view.tax,
        total=view.total,
        eta_minutes=view.eta_minutes,
        delivery_address=view.delivery_address,
        city=view.city,
        high_value_confirmed=view.high_value_confirmed,
        cancellation_reason=view.cancellation_reason,
        items=[OrderItemResponse.model_validate(item) for item in view.items],
        created_at=view.created_at,
        updated_at=view.updated_at,
    )


@router.post("/preview", response_model=OrderPreviewResponse)
def create_order_preview(
    payload: OrderPreviewRequest = OrderPreviewRequest(),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    """Preview the user's cart and issue a server-side confirmation token."""
    preview = preview_order(
        db,
        user_context,
        delivery_address=payload.delivery_address,
    )
    return OrderPreviewResponse(
        confirmation_token=preview.confirmation_token,
        confirmation_id=preview.confirmation_id,
        restaurant_id=preview.restaurant_id,
        restaurant_name=preview.restaurant_name,
        items=[OrderPreviewItemResponse.model_validate(i) for i in preview.items],
        subtotal=preview.subtotal,
        delivery_fee=preview.delivery_fee,
        tax=preview.tax,
        total=preview.total,
        eta_minutes=preview.eta_minutes,
        delivery_address=preview.delivery_address,
        city=preview.city,
        default_budget=preview.default_budget,
        exceeds_budget=preview.exceeds_budget,
        requires_high_value_confirm=preview.requires_high_value_confirm,
        warnings=preview.warnings,
        expires_at=preview.expires_at,
    )


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def submit_order(
    payload: PlaceOrderRequest,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Atomically place an order after verifying confirmation, safety, and high-value approval."""
    effective_key = payload.idempotency_key or x_idempotency_key
    order = place_order(
        db,
        user_context,
        confirmation_token=payload.confirmation_token,
        user_confirmed=payload.user_confirmed,
        high_value_confirmed=payload.high_value_confirmed,
        delivery_address=payload.delivery_address,
        idempotency_key=effective_key,
    )
    return _to_order_response(order)


@router.get("", response_model=List[OrderResponse])
def read_orders(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> List[OrderResponse]:
    """List all orders belonging to the authenticated user."""
    return [_to_order_response(o) for o in list_orders(db, user_context)]


@router.get("/{order_id}", response_model=OrderResponse)
def read_order_detail(
    order_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Retrieve a single order owned by the authenticated user."""
    return _to_order_response(get_order(db, user_context, order_id))


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_user_order(
    order_id: str,
    payload: OrderCancelRequest = OrderCancelRequest(),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Cancel an order owned by the user if still in PLACED or ACCEPTED status."""
    return _to_order_response(
        cancel_order(db, user_context, order_id=order_id, reason=payload.reason)
    )


@router.post("/{order_id}/simulate-next", response_model=OrderResponse, tags=["Simulator"])
def simulate_next_status(
    order_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Advance an owned active order to the next lifecycle state for testing/demo."""
    return _to_order_response(
        advance_order_status(db, order_id, owner_user_id=user_context.user_id)
    )


@router.get("/{order_id}/stream", tags=["Orders"])
async def stream_order_status(
    order_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Push real-time order lifecycle transitions over SSE (ownership verified upfront)."""
    # Verify ownership before opening the streaming response (returns 404 if not owned)
    initial_order = get_order(db, user_context, order_id)
    initial_payload = _to_order_response(initial_order).model_dump(mode="json")

    async def _event_stream():
        last_status = initial_payload["status"]
        yield f"event: status\ndata: {json.dumps(initial_payload, ensure_ascii=False)}\n\n"

        if last_status in ("DELIVERED", "CANCELLED"):
            yield f"event: done\ndata: {json.dumps({'order_id': order_id, 'status': last_status})}\n\n"
            return

        session_factory = get_session_factory()
        for _ in range(180):  # ~6 minutes max per SSE connection
            await asyncio.sleep(2.0)
            try:
                with session_factory() as poll_db:
                    current = get_order(poll_db, user_context, order_id)
                    payload = _to_order_response(current).model_dump(mode="json")
            except Exception:
                break

            if payload["status"] != last_status:
                last_status = payload["status"]
                yield f"event: status\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                if last_status in ("DELIVERED", "CANCELLED"):
                    yield f"event: done\ndata: {json.dumps({'order_id': order_id, 'status': last_status})}\n\n"
                    return
            else:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
