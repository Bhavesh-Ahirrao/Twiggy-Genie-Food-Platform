"""Authenticated user cart API routes (/api/cart)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_context
from app.db.session import get_db
from app.schemas.commerce import (
    CartItemAddRequest,
    CartItemResponse,
    CartItemUpdateRequest,
    CartResponse,
)
from app.services.auth_service import UserContext
from app.services.cart_service import (
    CartView,
    add_item_to_cart,
    clear_cart,
    get_cart,
    remove_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


def _to_cart_response(view: CartView) -> CartResponse:
    return CartResponse(
        cart_id=view.cart_id,
        user_id=view.user_id,
        restaurant_id=view.restaurant_id,
        restaurant_name=view.restaurant_name,
        restaurant_is_open=view.restaurant_is_open,
        items=[CartItemResponse.model_validate(item) for item in view.items],
        subtotal=view.subtotal,
        delivery_fee=view.delivery_fee,
        tax=view.tax,
        total=view.total,
        eta_minutes=view.eta_minutes,
        distance_km=view.distance_km,
        distance_source=view.distance_source,
        default_budget=view.default_budget,
        exceeds_budget=view.exceeds_budget,
        requires_high_value_confirm=view.requires_high_value_confirm,
        safety_warnings=view.safety_warnings,
    )


@router.get("", response_model=CartResponse)
def read_cart(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> CartResponse:
    """View the authenticated user's active cart with pricing, ETA, and warnings."""
    return _to_cart_response(get_cart(db, user_context))


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    payload: CartItemAddRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Add a dish to the user's cart after enforcing diet, allergen, open, and single-restaurant rules."""
    view = add_item_to_cart(
        db,
        user_context,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        special_instructions=payload.special_instructions,
        replace_cart=payload.replace_cart,
        restaurant_id=payload.restaurant_id,
    )
    return _to_cart_response(view)


@router.put("/items/{item_id}", response_model=CartResponse)
def modify_cart_item(
    item_id: str,
    payload: CartItemUpdateRequest,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Update quantity (0 removes) or instructions for a cart item owned by the user."""
    view = update_cart_item(
        db,
        user_context,
        item_id=item_id,
        quantity=payload.quantity,
        special_instructions=payload.special_instructions,
    )
    return _to_cart_response(view)


@router.delete("/items/{item_id}", response_model=CartResponse)
def delete_cart_item(
    item_id: str,
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Remove a single cart item owned by the user."""
    return _to_cart_response(remove_cart_item(db, user_context, item_id=item_id))


@router.delete("", response_model=CartResponse)
def empty_cart(
    user_context: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Clear all items from the authenticated user's cart."""
    return _to_cart_response(clear_cart(db, user_context))
