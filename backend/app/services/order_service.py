"""Transactional order preview, confirmation, placement, tracking, and cancellation service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import List, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import (
    constant_time_equals,
    generate_opaque_token,
    hash_opaque_token,
)
from app.models.commerce import Cart, Confirmation, Order, OrderItem
from app.services.auth_service import UserContext
from app.services.cart_service import get_or_create_cart
from app.services.eta import DEFAULT_PREP_MINUTES, calculate_eta
from app.services.exceptions import (
    ConflictError,
    ConfirmationRequiredError,
    NotFoundError,
    SafetyViolationError,
)
from app.services.pricing import calculate_order_pricing
from app.services.safety import validate_order_constraints

CONFIRMATION_TTL_MINUTES = 15
CANCELLABLE_STATUSES = ("PLACED", "ACCEPTED")


@dataclass
class OrderPreviewResult:
    confirmation_token: str
    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    items: List[dict]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    warnings: List[str]
    expires_at: datetime


@dataclass
class OrderItemView:
    id: str
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    allergens: List[str]


@dataclass
class OrderView:
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    high_value_confirmed: bool
    cancellation_reason: Optional[str]
    items: List[OrderItemView]
    created_at: datetime
    updated_at: datetime


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_cart_snapshot_hash(cart: Cart) -> str:
    payload = {
        "restaurant_id": cart.restaurant_id,
        "items": sorted(
            [
                {
                    "dish_id": ci.dish_id,
                    "qty": ci.quantity,
                    "price": ci.dish.price,
                }
                for ci in cart.items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def create_confirmation_record(
    db: Session,
    *,
    user_id: str,
    snapshot_hash: str,
    total_amount: int,
    requires_high_value_confirm: bool,
    cart_id: Optional[str] = None,
    group_order_id: Optional[str] = None,
) -> tuple[Confirmation, str, datetime]:
    """Create and persist a one-time hashed Confirmation record for solo or group checkout."""
    raw_token = generate_opaque_token("tg_cfm_")
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
    confirmation = Confirmation(
        user_id=user_id,
        cart_id=cart_id,
        group_order_id=group_order_id,
        token_hash=hash_opaque_token(raw_token),
        cart_snapshot_hash=snapshot_hash,
        total_amount=total_amount,
        requires_high_value_confirm=requires_high_value_confirm,
        user_confirmed=False,
        high_value_confirmed=False,
        status="PENDING",
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()
    db.refresh(confirmation)
    return confirmation, raw_token, expires_at


def verify_pending_confirmation(
    db: Session,
    *,
    user_id: str,
    confirmation_token: str,
    group_order_id: Optional[str] = None,
) -> Confirmation:
    """Validate ownership, PENDING state, scope, and expiry of a Confirmation token."""
    token_hash = hash_opaque_token(confirmation_token.strip())
    stmt = select(Confirmation).where(
        Confirmation.token_hash == token_hash,
        Confirmation.user_id == user_id,
    )
    if group_order_id is not None:
        stmt = stmt.where(Confirmation.group_order_id == group_order_id)
    else:
        stmt = stmt.where(Confirmation.group_order_id.is_(None))

    confirmation = db.scalar(stmt)
    if confirmation is None:
        raise ConfirmationRequiredError(
            "Invalid confirmation token. Call preview_order first to review the cart.",
            code="INVALID_CONFIRMATION_TOKEN",
        )

    if confirmation.status != "PENDING":
        raise ConfirmationRequiredError(
            f"Confirmation token is no longer active (status={confirmation.status}).",
            code="CONFIRMATION_ALREADY_USED",
        )

    if _ensure_utc(confirmation.expires_at) < datetime.now(timezone.utc):
        confirmation.status = "EXPIRED"
        db.add(confirmation)
        db.commit()
        raise ConfirmationRequiredError(
            "Confirmation token has expired. Please preview the order again.",
            code="CONFIRMATION_EXPIRED",
        )
    return confirmation


def consume_confirmation_atomically(
    db: Session,
    *,
    confirmation_id: str,
    user_id: str,
    high_value_confirmed: bool,
) -> None:
    """Atomically transition PENDING -> USED to prevent replay or concurrent duplicate orders."""
    consume_result = db.execute(
        update(Confirmation)
        .where(
            Confirmation.id == confirmation_id,
            Confirmation.user_id == user_id,
            Confirmation.status == "PENDING",
        )
        .values(
            user_confirmed=True,
            high_value_confirmed=high_value_confirmed,
            status="USED",
        )
    )
    if consume_result.rowcount != 1:
        db.rollback()
        raise ConfirmationRequiredError(
            "Confirmation token has already been used.",
            code="CONFIRMATION_ALREADY_USED",
        )


def serialize_order(order: Order) -> OrderView:
    items = [
        OrderItemView(
            id=oi.id,
            dish_id=oi.dish_id,
            dish_name=oi.dish_name_snapshot,
            unit_price=oi.unit_price_snapshot,
            quantity=oi.quantity,
            line_total=oi.unit_price_snapshot * oi.quantity,
            veg_type=oi.veg_type_snapshot,
            allergens=list(oi.allergens_snapshot or []),
        )
        for oi in order.items
    ]
    return OrderView(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else order.restaurant_id,
        status=order.status,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        tax=order.tax,
        total=order.total,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address_snapshot,
        city=order.city_snapshot,
        high_value_confirmed=order.high_value_confirmed,
        cancellation_reason=order.cancellation_reason,
        items=items,
        created_at=_ensure_utc(order.created_at),
        updated_at=_ensure_utc(order.updated_at),
    )


def preview_order(
    db: Session,
    user_context: UserContext,
    *,
    delivery_address: Optional[str] = None,
) -> OrderPreviewResult:
    """Create a non-mutating server-side preview + Confirmation token for checkout."""
    cart = get_or_create_cart(db, user_context.user_id)
    if not cart.items or cart.restaurant is None:
        raise SafetyViolationError(
            "Cart is empty. Add at least one dish before previewing an order.",
            code="EMPTY_CART",
        )

    restaurant = cart.restaurant
    dishes_and_qtys = [(ci.dish, ci.quantity) for ci in cart.items]
    subtotal = sum(d.price * q for d, q in dishes_and_qtys)
    pricing = calculate_order_pricing(subtotal)

    # Validate non-budget hard guardrails (restaurant open, availability, diet, allergens)
    # Pass high_value_confirmed=True here solely so preview can RETURN the warning + flag cleanly
    safety = validate_order_constraints(
        restaurant=restaurant,
        dishes_and_quantities=dishes_and_qtys,
        user_diet=user_context.diet,
        user_allergens=user_context.allergens,
        total_amount=pricing.total,
        default_budget=user_context.default_budget,
        high_value_confirmed=True,
    )
    if not safety.allowed:
        raise SafetyViolationError(
            safety.message,
            code=safety.code or "SAFETY_VIOLATION",
            reasons=safety.reasons,
        )

    settings = get_settings()
    requires_hv = pricing.total > settings.high_value_order_threshold_inr
    warnings = list(safety.warnings)
    if requires_hv:
        warnings = [
            w for w in warnings if "explicitly approved" not in w.lower()
        ]
        warnings.append(
            f"Order total (₹{pricing.total}) exceeds ₹{settings.high_value_order_threshold_inr}. "
            "Explicit high-value confirmation is required to place this order."
        )

    max_prep = max(d.prep_minutes for d, _ in dishes_and_qtys) or DEFAULT_PREP_MINUTES
    eta = calculate_eta(
        prep_minutes=max_prep,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_context.lat,
        user_lng=user_context.lng,
        user_city=user_context.city,
        restaurant_city=restaurant.city,
    )

    snapshot_hash = _compute_cart_snapshot_hash(cart)
    confirmation, raw_token, expires_at = create_confirmation_record(
        db,
        user_id=user_context.user_id,
        cart_id=cart.id,
        snapshot_hash=snapshot_hash,
        total_amount=pricing.total,
        requires_high_value_confirm=requires_hv,
    )

    address = (delivery_address or user_context.delivery_address or f"{user_context.city} City Center").strip()

    return OrderPreviewResult(
        confirmation_token=raw_token,
        confirmation_id=confirmation.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=[
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "unit_price": d.price,
                "quantity": q,
                "line_total": d.price * q,
            }
            for d, q in dishes_and_qtys
        ],
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        tax=pricing.tax,
        total=pricing.total,
        eta_minutes=eta.eta_minutes,
        delivery_address=address,
        city=user_context.city,
        default_budget=user_context.default_budget,
        exceeds_budget=safety.exceeds_budget,
        requires_high_value_confirm=requires_hv,
        warnings=warnings,
        expires_at=expires_at,
    )


def place_order(
    db: Session,
    user_context: UserContext,
    *,
    confirmation_token: str,
    user_confirmed: bool = False,
    high_value_confirmed: bool = False,
    delivery_address: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> OrderView:
    """Atomically validate confirmation + guardrails, create Order, and clear cart."""
    clean_idem = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    # 1. Idempotency check (prevents duplicate order creation on retries)
    if clean_idem:
        existing_order = db.scalar(
            select(Order)
            .options(joinedload(Order.restaurant), joinedload(Order.items))
            .where(
                Order.user_id == user_context.user_id,
                Order.idempotency_key == clean_idem,
            )
        )
        if existing_order is not None:
            return serialize_order(existing_order)

    # 2. Explicit user confirmation gate
    if not user_confirmed:
        raise ConfirmationRequiredError(
            "Explicit user confirmation (user_confirmed=true) is required before placing an order.",
            code="USER_CONFIRMATION_REQUIRED",
        )

    # 3. Verify confirmation token belongs to authenticated user & is still valid
    confirmation = verify_pending_confirmation(
        db,
        user_id=user_context.user_id,
        confirmation_token=confirmation_token,
    )

    # 4. Load cart & verify snapshot hasn't drifted since preview
    cart = get_or_create_cart(db, user_context.user_id)
    if not cart.items or cart.restaurant is None:
        raise SafetyViolationError("Cart is empty.", code="EMPTY_CART")

    current_hash = _compute_cart_snapshot_hash(cart)
    if not constant_time_equals(current_hash, confirmation.cart_snapshot_hash):
        raise ConflictError(
            "Cart changed after preview. Please preview the order again before placing it.",
            code="CART_CHANGED_AFTER_PREVIEW",
        )

    restaurant = cart.restaurant
    dishes_and_qtys = [(ci.dish, ci.quantity) for ci in cart.items]
    subtotal = sum(d.price * q for d, q in dishes_and_qtys)
    pricing = calculate_order_pricing(subtotal)

    # 5. Re-run ALL safety & high-value checks independently at commit time
    safety = validate_order_constraints(
        restaurant=restaurant,
        dishes_and_quantities=dishes_and_qtys,
        user_diet=user_context.diet,
        user_allergens=user_context.allergens,
        total_amount=pricing.total,
        default_budget=user_context.default_budget,
        high_value_confirmed=high_value_confirmed,
    )
    if not safety.allowed:
        if safety.code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
            raise ConfirmationRequiredError(
                safety.message,
                code=safety.code,
                details={"total": pricing.total, "requires_high_value_confirm": True},
            )
        raise SafetyViolationError(
            safety.message,
            code=safety.code or "SAFETY_VIOLATION",
            reasons=safety.reasons,
        )

    max_prep = max(d.prep_minutes for d, _ in dishes_and_qtys) or DEFAULT_PREP_MINUTES
    eta = calculate_eta(
        prep_minutes=max_prep,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_context.lat,
        user_lng=user_context.lng,
        user_city=user_context.city,
        restaurant_city=restaurant.city,
    )
    address = (delivery_address or user_context.delivery_address or f"{user_context.city} City Center").strip()

    # 6. Atomic confirmation consumption (prevents replay/concurrent duplicate orders)
    hv_flag = bool(safety.requires_high_value_confirm and high_value_confirmed)
    consume_confirmation_atomically(
        db,
        confirmation_id=confirmation.id,
        user_id=user_context.user_id,
        high_value_confirmed=hv_flag,
    )

    order = Order(
        user_id=user_context.user_id,
        restaurant_id=restaurant.id,
        status="PLACED",
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        tax=pricing.tax,
        total=pricing.total,
        eta_minutes=eta.eta_minutes,
        delivery_address_snapshot=address,
        city_snapshot=user_context.city,
        high_value_confirmed=hv_flag,
        idempotency_key=clean_idem,
    )
    db.add(order)
    db.flush()

    for dish, qty in dishes_and_qtys:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                unit_price_snapshot=dish.price,
                quantity=qty,
                veg_type_snapshot=dish.veg_type,
                allergens_snapshot=list(dish.allergens) if isinstance(dish.allergens, list) else [],
            )
        )

    for ci in list(cart.items):
        cart.items.remove(ci)
        db.delete(ci)
    cart.restaurant_id = None

    db.commit()

    created = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order.id)
    )
    return serialize_order(created)  # type: ignore[arg-type]


def list_orders(db: Session, user_context: UserContext) -> List[OrderView]:
    """List only the authenticated user's orders, newest first."""
    orders = list(
        db.scalars(
            select(Order)
            .options(joinedload(Order.restaurant), joinedload(Order.items))
            .where(Order.user_id == user_context.user_id)
            .order_by(Order.created_at.desc())
        ).unique().all()
    )
    return [serialize_order(o) for o in orders]


def get_order(
    db: Session,
    user_context: UserContext,
    order_id: Optional[str] = None,
) -> OrderView:
    """Fetch a single order strictly owned by the authenticated user."""
    stmt = (
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.user_id == user_context.user_id)
    )
    if order_id:
        stmt = stmt.where(Order.id == order_id.strip())
    else:
        stmt = stmt.order_by(Order.created_at.desc()).limit(1)

    order = db.scalar(stmt)
    if order is None:
        raise NotFoundError("Order not found", code="ORDER_NOT_FOUND")
    return serialize_order(order)


def cancel_order(
    db: Session,
    user_context: UserContext,
    *,
    order_id: str,
    reason: Optional[str] = None,
) -> OrderView:
    """Cancel an order owned by the authenticated user if status allows cancellation."""
    order = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(
            Order.id == order_id.strip(),
            Order.user_id == user_context.user_id,
        )
    )
    if order is None:
        raise NotFoundError("Order not found", code="ORDER_NOT_FOUND")

    if order.status == "CANCELLED":
        raise ConflictError(
            "Order has already been cancelled.",
            code="ORDER_ALREADY_CANCELLED",
        )
    if order.status not in CANCELLABLE_STATUSES:
        raise ConflictError(
            f"Order cannot be cancelled once it is in '{order.status}' status. "
            f"Cancellation is only permitted in {', '.join(CANCELLABLE_STATUSES)}.",
            code="ORDER_NOT_CANCELLABLE",
            details={"current_status": order.status},
        )

    order.status = "CANCELLED"
    order.cancellation_reason = (reason or "Cancelled by user").strip()[:300]
    db.add(order)
    db.commit()
    db.refresh(order)
    return serialize_order(order)
