"""User-isolated shopping cart service enforcing single-restaurant and safety rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem
from app.services.auth_service import UserContext
from app.services.eta import DEFAULT_PREP_MINUTES, calculate_eta
from app.services.exceptions import (
    ConflictError,
    NotFoundError,
    SafetyViolationError,
)
from app.services.pricing import calculate_order_pricing
from app.services.safety import (
    validate_allergens,
    validate_budget,
    validate_dietary_preference,
    validate_dish_availability,
    validate_restaurant_status,
)


@dataclass
class CartItemView:
    id: str
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: List[str]
    prep_minutes: int
    special_instructions: str


@dataclass
class CartView:
    cart_id: str
    user_id: str
    restaurant_id: Optional[str]
    restaurant_name: Optional[str]
    restaurant_is_open: Optional[bool]
    items: List[CartItemView]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    distance_km: float
    distance_source: str
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    safety_warnings: List[str] = field(default_factory=list)


def get_or_create_cart(db: Session, user_id: str) -> Cart:
    """Return the user's single active cart, creating one if absent."""
    cart = db.scalar(
        select(Cart)
        .options(
            joinedload(Cart.restaurant),
            joinedload(Cart.items).joinedload(CartItem.dish),
        )
        .where(Cart.user_id == user_id)
    )
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None)
        db.add(cart)
        db.commit()
        db.refresh(cart)
        return db.scalar(
            select(Cart)
            .options(
                joinedload(Cart.restaurant),
                joinedload(Cart.items).joinedload(CartItem.dish),
            )
            .where(Cart.id == cart.id)
        )  # type: ignore[return-value]
    return cart


def serialize_cart(cart: Cart, user_context: UserContext) -> CartView:
    """Build full CartView with deterministic pricing, ETA, and budget warnings."""
    item_views: List[CartItemView] = []
    subtotal = 0
    max_prep = 0
    warnings: List[str] = []

    for ci in sorted(cart.items, key=lambda x: x.created_at):
        dish = ci.dish
        line_total = dish.price * ci.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        item_views.append(
            CartItemView(
                id=ci.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens) if isinstance(dish.allergens, list) else [],
                prep_minutes=dish.prep_minutes,
                special_instructions=ci.special_instructions,
            )
        )

    pricing = calculate_order_pricing(subtotal)
    restaurant = cart.restaurant
    eta_mins = 0
    distance_km = 0.0
    distance_source = "none"

    if restaurant is not None and item_views:
        eta = calculate_eta(
            prep_minutes=max_prep or DEFAULT_PREP_MINUTES,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user_context.lat,
            user_lng=user_context.lng,
            user_city=user_context.city,
            restaurant_city=restaurant.city,
        )
        eta_mins = eta.eta_minutes
        distance_km = eta.distance_km
        distance_source = eta.distance_source
        if not restaurant.is_open:
            warnings.append(f"'{restaurant.name}' is currently closed and cannot accept orders.")

    budget_check = validate_budget(
        pricing.total,
        user_context.default_budget,
        high_value_confirmed=False,
    )
    warnings.extend(budget_check.warnings)
    if budget_check.requires_high_value_confirm and pricing.total > 0:
        warnings.append(budget_check.message)

    return CartView(
        cart_id=cart.id,
        user_id=cart.user_id,
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        items=item_views,
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        tax=pricing.tax,
        total=pricing.total,
        eta_minutes=eta_mins,
        distance_km=distance_km,
        distance_source=distance_source,
        default_budget=user_context.default_budget,
        exceeds_budget=budget_check.exceeds_budget,
        requires_high_value_confirm=budget_check.requires_high_value_confirm,
        safety_warnings=warnings,
    )


def get_cart(db: Session, user_context: UserContext) -> CartView:
    """Return the authenticated user's cart view."""
    cart = get_or_create_cart(db, user_context.user_id)
    return serialize_cart(cart, user_context)


def add_item_to_cart(
    db: Session,
    user_context: UserContext,
    *,
    dish_id: str,
    quantity: int = 1,
    special_instructions: str = "",
    replace_cart: bool = False,
    restaurant_id: Optional[str] = None,
) -> CartView:
    """Add or increment a dish inside the authenticated user's cart transactionally."""
    if quantity <= 0:
        raise SafetyViolationError(
            "Quantity must be a positive integer",
            code="INVALID_QUANTITY",
        )

    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id.strip())
    )
    if dish is None:
        raise NotFoundError(f"Dish '{dish_id}' not found", code="DISH_NOT_FOUND")

    restaurant = dish.restaurant
    if restaurant_id and restaurant.id != restaurant_id.strip():
        raise ConflictError(
            f"Dish '{dish.id}' belongs to restaurant '{restaurant.id}', not '{restaurant_id}'",
            code="RESTAURANT_DISH_MISMATCH",
        )

    # Centralized mandatory safety checks BEFORE mutating cart
    for check in (
        validate_restaurant_status(restaurant),
        validate_dish_availability(dish),
        validate_dietary_preference(user_context.diet, dish),
        validate_allergens(user_context.allergens, dish),
    ):
        if not check.allowed:
            raise SafetyViolationError(
                check.message,
                code=check.code or "SAFETY_VIOLATION",
                reasons=check.reasons,
            )

    cart = get_or_create_cart(db, user_context.user_id)

    # Enforce single-restaurant cart rule
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id and cart.items:
        if not replace_cart:
            raise ConflictError(
                f"Your cart currently contains items from '{cart.restaurant.name}' ({cart.restaurant_id}). "
                "Clear your cart or pass replace_cart=true to switch restaurants.",
                code="DIFFERENT_RESTAURANT_IN_CART",
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": restaurant.id,
                },
            )
        for existing in list(cart.items):
            db.delete(existing)
        cart.items.clear()
        db.flush()

    cart.restaurant_id = restaurant.id
    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item is not None:
        existing_item.quantity += quantity
        if special_instructions:
            existing_item.special_instructions = special_instructions.strip()
        db.add(existing_item)
    else:
        new_item = CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=quantity,
            special_instructions=special_instructions.strip(),
        )
        db.add(new_item)

    db.commit()
    db.expire_all()
    refreshed = get_or_create_cart(db, user_context.user_id)
    return serialize_cart(refreshed, user_context)


def update_cart_item(
    db: Session,
    user_context: UserContext,
    *,
    item_id: str,
    quantity: int,
    special_instructions: Optional[str] = None,
) -> CartView:
    """Update quantity/notes for a cart item owned by the authenticated user."""
    if quantity < 0:
        raise SafetyViolationError(
            "Quantity cannot be negative",
            code="INVALID_QUANTITY",
        )

    cart = get_or_create_cart(db, user_context.user_id)
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise NotFoundError("Cart item not found", code="CART_ITEM_NOT_FOUND")

    if quantity == 0:
        remaining = [i for i in cart.items if i.id != item_id]
        cart.items.remove(item)
        db.delete(item)
        if not remaining:
            cart.restaurant_id = None
        db.commit()
    else:
        # Re-validate safety & availability before raising quantity
        restaurant = cart.restaurant
        if restaurant is None:
            raise ConflictError("Cart restaurant reference is missing", code="CART_INVALID")
        for check in (
            validate_restaurant_status(restaurant),
            validate_dish_availability(item.dish),
            validate_dietary_preference(user_context.diet, item.dish),
            validate_allergens(user_context.allergens, item.dish),
        ):
            if not check.allowed:
                raise SafetyViolationError(
                    check.message,
                    code=check.code or "SAFETY_VIOLATION",
                    reasons=check.reasons,
                )
        item.quantity = quantity
        if special_instructions is not None:
            item.special_instructions = special_instructions.strip()
        db.add(item)
        db.commit()

    db.expire_all()
    return serialize_cart(get_or_create_cart(db, user_context.user_id), user_context)


def remove_cart_item(
    db: Session,
    user_context: UserContext,
    *,
    item_id: str,
) -> CartView:
    """Delete one item owned by the authenticated user."""
    return update_cart_item(db, user_context, item_id=item_id, quantity=0)


def clear_cart(db: Session, user_context: UserContext) -> CartView:
    """Remove all items from the authenticated user's cart."""
    cart = get_or_create_cart(db, user_context.user_id)
    for item in list(cart.items):
        cart.items.remove(item)
        db.delete(item)
    cart.restaurant_id = None
    db.commit()
    db.expire_all()
    return serialize_cart(get_or_create_cart(db, user_context.user_id), user_context)
