"""REST API routes for collaborative Group Orders (/api/group-orders)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_context
from app.api.orders import _to_order_response
from app.db.session import get_db
from app.schemas.commerce import OrderResponse
from app.schemas.group_order import (
    GroupInvitePreviewResponse,
    GroupItemAddRequest,
    GroupItemUpdateRequest,
    GroupOrderCancelRequest,
    GroupOrderCreatedResponse,
    GroupOrderCreateRequest,
    GroupOrderJoinRequest,
    GroupOrderPreviewRequest,
    GroupOrderPreviewResponse,
    GroupOrderResponse,
    GroupOrderSummaryResponse,
    GroupPlaceOrderRequest,
    GroupReadyRequest,
)
from app.services.auth_service import UserContext
from app.services.group_order_service import (
    add_group_item,
    cancel_group_order,
    create_group_order,
    get_group_order,
    join_group_order,
    list_user_group_orders,
    lock_group_order,
    place_group_order,
    preview_group_order,
    preview_invite,
    remove_group_item,
    set_member_ready,
    unlock_group_order,
    update_group_item,
)

router = APIRouter(prefix="/api/group-orders", tags=["Group Orders"])


@router.post("", response_model=GroupOrderCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_group(
    payload: GroupOrderCreateRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderCreatedResponse:
    """Create a group order and return a one-time secure shareable invitation link."""
    group, raw_invite = create_group_order(
        db,
        user_context,
        restaurant_id=payload.restaurant_id,
        title=payload.title,
        split_mode=payload.split_mode,
        delivery_address=payload.delivery_address,
        max_members=payload.max_members,
        expires_in_minutes=payload.expires_in_minutes,
    )
    return GroupOrderCreatedResponse(
        group=group,
        invite_token=raw_invite,
        invite_path=f"/groups/join/{raw_invite}",
    )


@router.get("", response_model=List[GroupOrderSummaryResponse])
def list_my_groups(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> List[GroupOrderSummaryResponse]:
    """List group orders the authenticated user hosts or joined."""
    return list_user_group_orders(db, user_context)


@router.get("/invite/{invite_token}", response_model=GroupInvitePreviewResponse)
def read_invite_preview(
    invite_token: str,
    db: Session = Depends(get_db),
) -> GroupInvitePreviewResponse:
    """Public non-PII preview of a shareable group order invitation link."""
    return preview_invite(db, invite_token)


@router.post("/join", response_model=GroupOrderResponse)
def join_group(
    payload: GroupOrderJoinRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Join an OPEN group order using its secure invitation token."""
    return join_group_order(
        db,
        user_context,
        invite_token=payload.invite_token,
        display_name=payload.display_name,
    )


@router.get("/{group_id}", response_model=GroupOrderResponse)
def read_group_detail(
    group_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Retrieve shared cart, participants, split shares, and warnings (members only)."""
    return get_group_order(db, user_context, group_id)


@router.post("/{group_id}/items", response_model=GroupOrderResponse)
def add_item_to_group(
    group_id: str,
    payload: GroupItemAddRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Add or increment a dish for the authenticated participant."""
    return add_group_item(
        db,
        user_context,
        group_id=group_id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        special_instructions=payload.special_instructions,
        expected_version=payload.expected_version,
    )


@router.put("/{group_id}/items/{item_id}", response_model=GroupOrderResponse)
def update_item_in_group(
    group_id: str,
    item_id: str,
    payload: GroupItemUpdateRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Update quantity/instructions of a participant's own item (or host)."""
    return update_group_item(
        db,
        user_context,
        group_id=group_id,
        item_id=item_id,
        quantity=payload.quantity,
        special_instructions=payload.special_instructions,
        expected_version=payload.expected_version,
    )


@router.delete("/{group_id}/items/{item_id}", response_model=GroupOrderResponse)
def delete_item_from_group(
    group_id: str,
    item_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Remove a participant's own item (or host)."""
    return remove_group_item(db, user_context, group_id=group_id, item_id=item_id)


@router.post("/{group_id}/ready", response_model=GroupOrderResponse)
def mark_ready(
    group_id: str,
    payload: GroupReadyRequest = GroupReadyRequest(),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Mark the authenticated participant as READY or back to JOINED."""
    return set_member_ready(db, user_context, group_id=group_id, ready=payload.ready)


@router.post("/{group_id}/lock", response_model=GroupOrderResponse)
def close_group_for_checkout(
    group_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Host locks the group order so participants can no longer edit items."""
    return lock_group_order(db, user_context, group_id)


@router.post("/{group_id}/unlock", response_model=GroupOrderResponse)
def reopen_group(
    group_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Host unlocks a LOCKED group order and invalidates pending confirmation previews."""
    return unlock_group_order(db, user_context, group_id)


@router.post("/{group_id}/preview", response_model=GroupOrderPreviewResponse)
def create_group_preview(
    group_id: str,
    payload: GroupOrderPreviewRequest = GroupOrderPreviewRequest(),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderPreviewResponse:
    """Host reviews locked group order and receives a one-time Confirmation token."""
    return preview_group_order(
        db,
        user_context,
        group_id=group_id,
        delivery_address=payload.delivery_address,
    )


@router.post("/{group_id}/place-order", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def checkout_group_order(
    group_id: str,
    payload: GroupPlaceOrderRequest,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Host atomically places the group order using the Confirmation ID and safety guardrails."""
    effective_key = payload.idempotency_key or x_idempotency_key
    order = place_group_order(
        db,
        user_context,
        group_id=group_id,
        confirmation_token=payload.confirmation_token,
        user_confirmed=payload.user_confirmed,
        high_value_confirmed=payload.high_value_confirmed,
        delivery_address=payload.delivery_address,
        idempotency_key=effective_key,
    )
    return _to_order_response(order)


@router.post("/{group_id}/cancel", response_model=GroupOrderResponse)
def cancel_group(
    group_id: str,
    payload: GroupOrderCancelRequest = GroupOrderCancelRequest(),
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> GroupOrderResponse:
    """Host cancels an OPEN or LOCKED group order."""
    return cancel_group_order(db, user_context, group_id=group_id, reason=payload.reason)
