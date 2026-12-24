"""Collaborative Group Ordering service reusing core safety, pricing, ETA, and confirmation logic."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import (
    constant_time_equals,
    generate_opaque_token,
    hash_opaque_token,
)
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Confirmation, Order, OrderItem
from app.models.group_order import GroupOrder, GroupOrderItem, GroupOrderMember
from app.models.user import User
from app.schemas.group_order import (
    GroupInvitePreviewResponse,
    GroupMemberShareResponse,
    GroupOrderItemResponse,
    GroupOrderPreviewResponse,
    GroupOrderResponse,
    GroupOrderSummaryResponse,
)
from app.services.auth_service import UserContext
from app.services.eta import DEFAULT_PREP_MINUTES, calculate_eta
from app.services.exceptions import (
    ConflictError,
    ConfirmationRequiredError,
    ForbiddenError,
    NotFoundError,
    SafetyViolationError,
)
from app.services.order_service import (
    OrderView,
    _ensure_utc,
    consume_confirmation_atomically,
    create_confirmation_record,
    serialize_order,
    verify_pending_confirmation,
)
from app.services.pricing import calculate_order_pricing
from app.services.safety import (
    validate_allergens,
    validate_budget,
    validate_dietary_preference,
    validate_dish_availability,
    validate_restaurant_status,
)


def _safe_display_name(user_context: UserContext, explicit: Optional[str] = None) -> str:
    """Return a non-email public participant display name."""
    if explicit and explicit.strip():
        return explicit.strip()[:120]
    if user_context.full_name and user_context.full_name.strip():
        return user_context.full_name.strip()[:120]
    prefix = user_context.email.split("@", 1)[0] if user_context.email else "Guest"
    return (prefix[:40] or "Guest").strip()


def _is_expired(group: GroupOrder) -> bool:
    return _ensure_utc(group.expires_at) < datetime.now(timezone.utc)


def _load_group_full(
    db: Session,
    group_id: str,
    *,
    for_update: bool = False,
) -> Optional[GroupOrder]:
    clean_id = group_id.strip()
    if for_update and db.bind is not None and db.bind.dialect.name != "sqlite":
        # Lock only the base group_orders row (PostgreSQL forbids FOR UPDATE on nullable outer joins)
        locked_id = db.scalar(
            select(GroupOrder.id)
            .where(GroupOrder.id == clean_id)
            .with_for_update()
        )
        if locked_id is None:
            return None
    stmt = (
        select(GroupOrder)
        .options(
            joinedload(GroupOrder.restaurant),
            joinedload(GroupOrder.members),
            joinedload(GroupOrder.items).joinedload(GroupOrderItem.dish),
        )
        .where(GroupOrder.id == clean_id)
    )
    return db.scalar(stmt)


def _assert_version_matches(group: GroupOrder, expected_version: Optional[int]) -> None:
    if expected_version is not None and group.version != expected_version:
        raise ConflictError(
            "Group cart was updated by another participant. Please refresh and try again.",
            code="GROUP_VERSION_CONFLICT",
            details={"current_version": group.version, "expected_version": expected_version},
        )


def _expire_if_needed(db: Session, group: GroupOrder) -> None:
    if group.status in ("OPEN", "LOCKED") and _is_expired(group):
        group.status = "EXPIRED"
        db.add(group)
        db.execute(
            update(Confirmation)
            .where(Confirmation.group_order_id == group.id, Confirmation.status == "PENDING")
            .values(status="EXPIRED")
        )
        db.commit()


def _cancel_pending_group_confirmations(db: Session, group_id: str) -> None:
    db.execute(
        update(Confirmation)
        .where(Confirmation.group_order_id == group_id, Confirmation.status == "PENDING")
        .values(status="CANCELLED")
    )


def _compute_group_snapshot_hash(group: GroupOrder) -> str:
    payload = {
        "group_order_id": group.id,
        "restaurant_id": group.restaurant_id,
        "version": group.version,
        "items": sorted(
            [
                {
                    "member_id": gi.member_id,
                    "dish_id": gi.dish_id,
                    "qty": gi.quantity,
                    "price": gi.dish.price,
                }
                for gi in group.items
            ],
            key=lambda x: (x["member_id"], x["dish_id"]),
        ),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _allocate_integer_shares(total_fee: int, weights: List[int], host_idx: int) -> List[int]:
    """Deterministically distribute integer INR fees/taxes so shares sum EXACTLY to total_fee."""
    n = len(weights)
    if n == 0 or total_fee == 0:
        return [0] * n
    weight_sum = sum(weights)
    if weight_sum <= 0:
        shares = [0] * n
        shares[host_idx] = total_fee
        return shares

    shares = [
        int((Decimal(total_fee) * Decimal(w) / Decimal(weight_sum)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        for w in weights
    ]
    remainder = total_fee - sum(shares)
    shares[host_idx] += remainder
    return shares


def _load_fresh_profiles_map(db: Session, members: List[GroupOrderMember]) -> Dict[str, Tuple[str, List[str]]]:
    user_ids = [m.user_id for m in members if m.status != "LEFT"]
    if not user_ids:
        return {}
    users = list(
        db.scalars(
            select(User).options(joinedload(User.profile)).where(User.id.in_(user_ids))
        ).unique().all()
    )
    out: Dict[str, Tuple[str, List[str]]] = {}
    for u in users:
        if u.profile is not None:
            out[u.id] = (u.profile.diet, list(u.profile.allergens or []))
    return out


def _collect_shared_table_warnings(
    group: GroupOrder,
    active_members: List[GroupOrderMember],
    fresh_profiles: Dict[str, Tuple[str, List[str]]],
) -> List[str]:
    """Surface transparent warnings if one member's item conflicts with another member's diet/allergens."""
    warnings: List[str] = []
    seen = set()
    member_by_id = {m.id: m for m in active_members}
    host = next((m for m in active_members if m.role == "HOST"), None)

    for gi in group.items:
        owner = member_by_id.get(gi.member_id)
        if owner is None:
            continue
        dish = gi.dish

        # Check cross-diet alert against host
        if host is not None and host.id != owner.id:
            host_diet, _ = fresh_profiles.get(host.user_id, (host.diet_snapshot, list(host.allergens_snapshot or [])))
            host_diet_check = validate_dietary_preference(host_diet, dish)
            if not host_diet_check.allowed:
                msg = (
                    f"Shared-order note: '{dish.name}' (added by {owner.display_name}) "
                    f"differs from host's {host_diet} preference."
                )
                if msg not in seen:
                    seen.add(msg)
                    warnings.append(msg)

        # Check cross-contact allergen alert across all other active members (without leaking medical history)
        for other in active_members:
            if other.id == owner.id:
                continue
            _, other_allergens = fresh_profiles.get(
                other.user_id, (other.diet_snapshot, list(other.allergens_snapshot or []))
            )
            if not other_allergens:
                continue
            all_res = validate_allergens(other_allergens, dish)
            if not all_res.allowed:
                msg = (
                    f"Cross-contact allergen warning: '{dish.name}' (added by {owner.display_name}) "
                    f"contains an allergen avoided by {other.display_name}."
                )
                if msg not in seen:
                    seen.add(msg)
                    warnings.append(msg)
    return warnings


def serialize_group_order(
    db: Session,
    group: GroupOrder,
    viewer_context: UserContext,
) -> GroupOrderResponse:
    active_members = sorted(
        [m for m in group.members if m.status != "LEFT"],
        key=lambda m: (0 if m.role == "HOST" else 1, m.created_at),
    )
    viewer_member = next((m for m in active_members if m.user_id == viewer_context.user_id), None)
    if viewer_member is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")

    items_by_member: Dict[str, List[GroupOrderItem]] = defaultdict(list)
    for gi in sorted(group.items, key=lambda x: x.created_at):
        items_by_member[gi.member_id].append(gi)

    member_subtotals: List[int] = []
    max_prep = 0
    for m in active_members:
        sub = 0
        for gi in items_by_member.get(m.id, []):
            sub += gi.dish.price * gi.quantity
            max_prep = max(max_prep, gi.dish.prep_minutes)
        member_subtotals.append(sub)

    total_subtotal = sum(member_subtotals)
    pricing = calculate_order_pricing(total_subtotal)

    host_idx = next((idx for idx, m in enumerate(active_members) if m.role == "HOST"), 0)
    if group.split_mode == "EQUAL":
        weights = [1 for _ in active_members]
        delivery_shares = _allocate_integer_shares(pricing.delivery_fee, weights, host_idx)
        tax_shares = _allocate_integer_shares(pricing.tax, weights, host_idx)
        total_shares = _allocate_integer_shares(pricing.total, weights, host_idx)
    else:
        weights = member_subtotals
        delivery_shares = _allocate_integer_shares(pricing.delivery_fee, weights, host_idx)
        tax_shares = _allocate_integer_shares(pricing.tax, weights, host_idx)
        total_shares = [
            member_subtotals[i] + delivery_shares[i] + tax_shares[i]
            for i in range(len(active_members))
        ]

    member_views: List[GroupMemberShareResponse] = []
    for idx, m in enumerate(active_members):
        m_items = [
            GroupOrderItemResponse(
                id=gi.id,
                member_id=m.id,
                member_user_id=m.user_id,
                member_display_name=m.display_name,
                dish_id=gi.dish.id,
                dish_name=gi.dish.name,
                unit_price=gi.dish.price,
                quantity=gi.quantity,
                line_total=gi.dish.price * gi.quantity,
                veg_type=gi.dish.veg_type,
                jain_friendly=gi.dish.jain_friendly,
                allergens=list(gi.dish.allergens) if isinstance(gi.dish.allergens, list) else [],
                prep_minutes=gi.dish.prep_minutes,
                special_instructions=gi.special_instructions,
            )
            for gi in items_by_member.get(m.id, [])
        ]
        member_views.append(
            GroupMemberShareResponse(
                member_id=m.id,
                user_id=m.user_id,
                display_name=m.display_name,
                role=m.role,
                status=m.status,
                diet=m.diet_snapshot,
                items_subtotal=member_subtotals[idx],
                delivery_share=delivery_shares[idx],
                tax_share=tax_shares[idx],
                total_share=total_shares[idx],
                item_count=sum(i.quantity for i in m_items),
                items=m_items,
            )
        )

    rest = group.restaurant
    eta_mins = 0
    if rest is not None and total_subtotal > 0:
        eta = calculate_eta(
            prep_minutes=max_prep or DEFAULT_PREP_MINUTES,
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=viewer_context.lat if viewer_member.role == "HOST" else None,
            user_lng=viewer_context.lng if viewer_member.role == "HOST" else None,
            user_city=group.city_snapshot or rest.city,
            restaurant_city=rest.city,
        )
        eta_mins = eta.eta_minutes

    fresh_profiles = _load_fresh_profiles_map(db, active_members)
    warnings: List[str] = []
    if rest is not None and not rest.is_open:
        warnings.append(f"'{rest.name}' is currently closed and cannot accept orders.")
    warnings.extend(_collect_shared_table_warnings(group, active_members, fresh_profiles))

    budget_check = validate_budget(
        pricing.total,
        viewer_context.default_budget if viewer_member.role == "HOST" else None,
        high_value_confirmed=False,
    )
    warnings.extend(budget_check.warnings)
    if budget_check.requires_high_value_confirm and pricing.total > 0:
        warnings.append(budget_check.message)

    return GroupOrderResponse(
        id=group.id,
        title=group.title,
        host_user_id=group.host_user_id,
        my_user_id=viewer_context.user_id,
        my_role=viewer_member.role,
        my_member_id=viewer_member.id,
        restaurant_id=group.restaurant_id,
        restaurant_name=rest.name if rest else group.restaurant_id,
        restaurant_cuisine=rest.cuisine if rest else "",
        restaurant_is_open=bool(rest.is_open) if rest else False,
        city=group.city_snapshot,
        delivery_address=group.delivery_address_snapshot if viewer_member.role == "HOST" else "",
        status=group.status,
        split_mode=group.split_mode,
        max_members=group.max_members,
        version=group.version,
        order_id=group.order_id,
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        tax=pricing.tax,
        total=pricing.total,
        eta_minutes=eta_mins,
        default_budget=viewer_context.default_budget,
        exceeds_budget=budget_check.exceeds_budget,
        requires_high_value_confirm=budget_check.requires_high_value_confirm,
        safety_warnings=warnings,
        members=member_views,
        expires_at=_ensure_utc(group.expires_at),
        is_expired=_is_expired(group),
        created_at=_ensure_utc(group.created_at),
        updated_at=_ensure_utc(group.updated_at),
    )


def create_group_order(
    db: Session,
    host_context: UserContext,
    *,
    restaurant_id: str,
    title: str = "Group Order",
    split_mode: str = "BY_ITEM",
    delivery_address: Optional[str] = None,
    max_members: int = 10,
    expires_in_minutes: int = 120,
) -> Tuple[GroupOrderResponse, str]:
    """Create a new OPEN group order and return (view, raw_invite_token)."""
    restaurant = db.get(Restaurant, restaurant_id.strip())
    if restaurant is None:
        raise NotFoundError(f"Restaurant '{restaurant_id}' not found", code="RESTAURANT_NOT_FOUND")

    rest_check = validate_restaurant_status(restaurant)
    if not rest_check.allowed:
        raise SafetyViolationError(
            rest_check.message,
            code=rest_check.code or "RESTAURANT_CLOSED",
            reasons=rest_check.reasons,
        )

    raw_invite = generate_opaque_token("tg_grp_")
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=max(15, min(1440, int(expires_in_minutes))))
    address = (delivery_address or host_context.delivery_address or f"{restaurant.city} City Center").strip()

    group = GroupOrder(
        host_user_id=host_context.user_id,
        restaurant_id=restaurant.id,
        title=title.strip()[:120] or "Group Order",
        join_token_hash=hash_opaque_token(raw_invite),
        status="OPEN",
        split_mode=split_mode if split_mode in ("BY_ITEM", "EQUAL") else "BY_ITEM",
        delivery_address_snapshot=address,
        city_snapshot=host_context.city or restaurant.city,
        max_members=max(2, min(50, int(max_members))),
        version=1,
        expires_at=expires_at,
    )
    db.add(group)
    db.flush()

    host_member = GroupOrderMember(
        group_order_id=group.id,
        user_id=host_context.user_id,
        display_name=_safe_display_name(host_context),
        role="HOST",
        status="READY",
        diet_snapshot=host_context.diet,
        allergens_snapshot=list(host_context.allergens),
    )
    db.add(host_member)
    db.commit()

    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, host_context), raw_invite


def _find_group_by_invite_token(db: Session, raw_token: str) -> GroupOrder:
    token_hash = hash_opaque_token((raw_token or "").strip())
    group = db.scalar(
        select(GroupOrder)
        .options(joinedload(GroupOrder.restaurant), joinedload(GroupOrder.members))
        .where(GroupOrder.join_token_hash == token_hash)
    )
    if group is None:
        raise NotFoundError("Invalid or unknown invitation link.", code="INVALID_INVITE_TOKEN")
    _expire_if_needed(db, group)
    return group


def preview_invite(db: Session, raw_token: str) -> GroupInvitePreviewResponse:
    """Return non-PII metadata for a shareable invite link."""
    group = _find_group_by_invite_token(db, raw_token)
    active_count = sum(1 for m in group.members if m.status != "LEFT")
    expired = _is_expired(group) or group.status == "EXPIRED"
    joinable = (
        not expired
        and group.status == "OPEN"
        and active_count < group.max_members
        and bool(group.restaurant and group.restaurant.is_open)
    )
    return GroupInvitePreviewResponse(
        title=group.title,
        restaurant_id=group.restaurant_id,
        restaurant_name=group.restaurant.name if group.restaurant else group.restaurant_id,
        restaurant_cuisine=group.restaurant.cuisine if group.restaurant else "",
        restaurant_is_open=bool(group.restaurant.is_open) if group.restaurant else False,
        city=group.city_snapshot,
        status=group.status,
        member_count=active_count,
        max_members=group.max_members,
        expires_at=_ensure_utc(group.expires_at),
        is_expired=expired,
        is_joinable=joinable,
    )


def join_group_order(
    db: Session,
    user_context: UserContext,
    *,
    invite_token: str,
    display_name: Optional[str] = None,
) -> GroupOrderResponse:
    """Join an OPEN non-expired group order using its secure invitation token."""
    group = _find_group_by_invite_token(db, invite_token)
    if _is_expired(group) or group.status == "EXPIRED":
        raise ConflictError(
            "This group order invitation link has expired.",
            code="GROUP_INVITE_EXPIRED",
        )
    if group.status != "OPEN":
        raise ConflictError(
            f"This group order is no longer accepting new participants (status={group.status}).",
            code="GROUP_ORDER_NOT_OPEN",
        )

    existing = next((m for m in group.members if m.user_id == user_context.user_id), None)
    if existing is not None:
        if existing.status == "LEFT":
            existing.status = "JOINED"
            existing.display_name = _safe_display_name(user_context, display_name)
        existing.diet_snapshot = user_context.diet
        existing.allergens_snapshot = list(user_context.allergens)
        db.add(existing)
        db.commit()
    else:
        active_count = sum(1 for m in group.members if m.status != "LEFT")
        if active_count >= group.max_members:
            raise ConflictError(
                f"This group order is full ({group.max_members} participants max).",
                code="GROUP_ORDER_FULL",
            )
        db.add(
            GroupOrderMember(
                group_order_id=group.id,
                user_id=user_context.user_id,
                display_name=_safe_display_name(user_context, display_name),
                role="MEMBER",
                status="JOINED",
                diet_snapshot=user_context.diet,
                allergens_snapshot=list(user_context.allergens),
            )
        )
        db.commit()

    refreshed = None
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, user_context)


def list_user_group_orders(db: Session, user_context: UserContext) -> List[GroupOrderSummaryResponse]:
    """List all group orders the authenticated user hosts or participates in."""
    memberships = list(
        db.scalars(
            select(GroupOrderMember)
            .where(GroupOrderMember.user_id == user_context.user_id, GroupOrderMember.status != "LEFT")
        ).all()
    )
    if not memberships:
        return []

    role_by_group = {m.group_order_id: m.role for m in memberships}
    groups = list(
        db.scalars(
            select(GroupOrder)
            .options(
                joinedload(GroupOrder.restaurant),
                joinedload(GroupOrder.members),
                joinedload(GroupOrder.items).joinedload(GroupOrderItem.dish),
            )
            .where(GroupOrder.id.in_(list(role_by_group.keys())))
            .order_by(GroupOrder.updated_at.desc())
        ).unique().all()
    )
    summaries: List[GroupOrderSummaryResponse] = []
    for g in groups:
        _expire_if_needed(db, g)
        subtotal = sum(i.dish.price * i.quantity for i in g.items)
        pricing = calculate_order_pricing(subtotal)
        summaries.append(
            GroupOrderSummaryResponse(
                id=g.id,
                title=g.title,
                restaurant_id=g.restaurant_id,
                restaurant_name=g.restaurant.name if g.restaurant else g.restaurant_id,
                city=g.city_snapshot,
                status=g.status,
                my_role=role_by_group[g.id],
                member_count=sum(1 for m in g.members if m.status != "LEFT"),
                item_count=sum(i.quantity for i in g.items),
                total=pricing.total,
                order_id=g.order_id,
                expires_at=_ensure_utc(g.expires_at),
                updated_at=_ensure_utc(g.updated_at),
            )
        )
    return summaries


def get_group_order(db: Session, user_context: UserContext, group_id: str) -> GroupOrderResponse:
    """Return full shared cart view strictly for authenticated participants/host."""
    group = _load_group_full(db, group_id)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    return serialize_group_order(db, group, user_context)


def _require_member(group: GroupOrder, user_id: str) -> GroupOrderMember:
    member = next((m for m in group.members if m.user_id == user_id and m.status != "LEFT"), None)
    if member is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    return member


def _require_host(group: GroupOrder, user_id: str) -> GroupOrderMember:
    member = _require_member(group, user_id)
    if member.role != "HOST" or group.host_user_id != user_id:
        raise ForbiddenError(
            "Only the group order creator can perform this action.",
            code="HOST_ONLY_ACTION",
        )
    return member


def _bump_version_atomically(db: Session, group: GroupOrder, expected_status: str = "OPEN") -> None:
    """Optimistic concurrency guard: fails if another request mutated version or status first."""
    prev_version = group.version
    res = db.execute(
        update(GroupOrder)
        .where(
            GroupOrder.id == group.id,
            GroupOrder.status == expected_status,
            GroupOrder.version == prev_version,
        )
        .values(version=prev_version + 1)
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Group cart was modified concurrently. Please refresh and try again.",
            code="GROUP_CONCURRENT_MODIFICATION",
        )
    group.version = prev_version + 1


def add_group_item(
    db: Session,
    user_context: UserContext,
    *,
    group_id: str,
    dish_id: str,
    quantity: int = 1,
    special_instructions: str = "",
    expected_version: Optional[int] = None,
) -> GroupOrderResponse:
    """Add or increment a participant's own dish with full safety & concurrency validation."""
    if quantity <= 0:
        raise SafetyViolationError("Quantity must be a positive integer", code="INVALID_QUANTITY")

    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    member = _require_member(group, user_context.user_id)

    if group.status != "OPEN":
        raise ConflictError(
            f"Cannot modify items because group order is '{group.status}'.",
            code="GROUP_ORDER_LOCKED",
        )
    _assert_version_matches(group, expected_version)

    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id.strip())
    )
    if dish is None:
        raise NotFoundError(f"Dish '{dish_id}' not found", code="DISH_NOT_FOUND")
    if dish.restaurant_id != group.restaurant_id:
        raise ConflictError(
            f"Dish '{dish.name}' belongs to a different restaurant than this group order.",
            code="RESTAURANT_DISH_MISMATCH",
        )

    for check in (
        validate_restaurant_status(dish.restaurant),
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

    _bump_version_atomically(db, group, expected_status="OPEN")

    member.diet_snapshot = user_context.diet
    member.allergens_snapshot = list(user_context.allergens)
    if member.role != "HOST":
        member.status = "JOINED"
    db.add(member)

    existing_item = next(
        (i for i in group.items if i.member_id == member.id and i.dish_id == dish.id),
        None,
    )
    if existing_item is not None:
        existing_item.quantity += quantity
        if special_instructions:
            existing_item.special_instructions = special_instructions.strip()
        db.add(existing_item)
    else:
        db.add(
            GroupOrderItem(
                group_order_id=group.id,
                member_id=member.id,
                dish_id=dish.id,
                quantity=quantity,
                special_instructions=special_instructions.strip(),
            )
        )

    db.commit()
    db.expire_all()
    refreshed = None
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, user_context)


def update_group_item(
    db: Session,
    user_context: UserContext,
    *,
    group_id: str,
    item_id: str,
    quantity: int,
    special_instructions: Optional[str] = None,
    expected_version: Optional[int] = None,
) -> GroupOrderResponse:
    """Update or remove a group order item (strictly item owner or group host only)."""
    if quantity < 0:
        raise SafetyViolationError("Quantity cannot be negative", code="INVALID_QUANTITY")

    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    actor = _require_member(group, user_context.user_id)

    if group.status != "OPEN":
        raise ConflictError(
            f"Cannot modify items because group order is '{group.status}'.",
            code="GROUP_ORDER_LOCKED",
        )
    _assert_version_matches(group, expected_version)

    item = next((i for i in group.items if i.id == item_id.strip()), None)
    if item is None:
        raise NotFoundError("Group order item not found", code="GROUP_ITEM_NOT_FOUND")

    if item.member_id != actor.id and actor.role != "HOST":
        raise ForbiddenError(
            "You can only modify or remove your own items.",
            code="ITEM_OWNER_REQUIRED",
        )

    if quantity > 0:
        owner = next((m for m in group.members if m.id == item.member_id), actor)
        owner_diet = user_context.diet if owner.id == actor.id else owner.diet_snapshot
        owner_allergens = (
            user_context.allergens if owner.id == actor.id else list(owner.allergens_snapshot or [])
        )
        for check in (
            validate_restaurant_status(group.restaurant),
            validate_dish_availability(item.dish),
            validate_dietary_preference(owner_diet, item.dish),
            validate_allergens(owner_allergens, item.dish),
        ):
            if not check.allowed:
                raise SafetyViolationError(
                    check.message,
                    code=check.code or "SAFETY_VIOLATION",
                    reasons=check.reasons,
                )

    _bump_version_atomically(db, group, expected_status="OPEN")

    if quantity == 0:
        group.items.remove(item)
        db.delete(item)
    else:
        item.quantity = quantity
        if special_instructions is not None:
            item.special_instructions = special_instructions.strip()
        db.add(item)

    if actor.role != "HOST":
        actor.status = "JOINED"
        db.add(actor)

    db.commit()
    db.expire_all()
    refreshed = None
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, user_context)


def remove_group_item(
    db: Session,
    user_context: UserContext,
    *,
    group_id: str,
    item_id: str,
    expected_version: Optional[int] = None,
) -> GroupOrderResponse:
    return update_group_item(
        db,
        user_context,
        group_id=group_id,
        item_id=item_id,
        quantity=0,
        expected_version=expected_version,
    )


def set_member_ready(
    db: Session,
    user_context: UserContext,
    *,
    group_id: str,
    ready: bool = True,
) -> GroupOrderResponse:
    group = _load_group_full(db, group_id)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    member = _require_member(group, user_context.user_id)
    if group.status != "OPEN":
        raise ConflictError(
            f"Cannot update ready state when group order is '{group.status}'.",
            code="GROUP_ORDER_LOCKED",
        )
    member.status = "READY" if ready else "JOINED"
    db.add(member)
    db.commit()
    db.expire_all()
    refreshed = None
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, user_context)


def lock_group_order(db: Session, host_context: UserContext, group_id: str) -> GroupOrderResponse:
    """Host closes the group order for edits so checkout totals stay stable."""
    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    _require_host(group, host_context.user_id)

    if group.status == "LOCKED":
        return serialize_group_order(db, group, host_context)
    if group.status != "OPEN":
        raise ConflictError(
            f"Group order cannot be closed from status '{group.status}'.",
            code="GROUP_ORDER_INVALID_STATE",
        )

    res = db.execute(
        update(GroupOrder)
        .where(GroupOrder.id == group.id, GroupOrder.status == "OPEN", GroupOrder.version == group.version)
        .values(status="LOCKED", version=group.version + 1)
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Group order changed concurrently. Please refresh and try again.",
            code="GROUP_CONCURRENT_MODIFICATION",
        )
    db.commit()
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, host_context)


def unlock_group_order(db: Session, host_context: UserContext, group_id: str) -> GroupOrderResponse:
    """Host re-opens a LOCKED group order and invalidates any pending checkout previews."""
    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    _require_host(group, host_context.user_id)

    if group.status == "OPEN":
        return serialize_group_order(db, group, host_context)
    if group.status != "LOCKED":
        raise ConflictError(
            f"Group order cannot be re-opened from status '{group.status}'.",
            code="GROUP_ORDER_INVALID_STATE",
        )

    _cancel_pending_group_confirmations(db, group.id)
    res = db.execute(
        update(GroupOrder)
        .where(GroupOrder.id == group.id, GroupOrder.status == "LOCKED", GroupOrder.version == group.version)
        .values(status="OPEN", version=group.version + 1)
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Group order changed concurrently. Please refresh and try again.",
            code="GROUP_CONCURRENT_MODIFICATION",
        )
    db.commit()
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, host_context)


def _validate_all_group_items_for_checkout(
    db: Session,
    group: GroupOrder,
) -> tuple[list[GroupOrderMember], dict[str, tuple[str, list[str]]], list[str]]:
    if not group.items:
        raise SafetyViolationError(
            "Group cart is empty. Add at least one dish before checkout.",
            code="EMPTY_CART",
        )

    rest_check = validate_restaurant_status(group.restaurant)
    if not rest_check.allowed:
        raise SafetyViolationError(
            rest_check.message,
            code=rest_check.code or "RESTAURANT_CLOSED",
            reasons=rest_check.reasons,
        )

    active_members = [m for m in group.members if m.status != "LEFT"]
    member_by_id = {m.id: m for m in active_members}
    fresh_profiles = _load_fresh_profiles_map(db, active_members)

    for gi in group.items:
        dish = gi.dish
        if gi.quantity <= 0:
            raise SafetyViolationError("Invalid quantity in group cart.", code="INVALID_QUANTITY")
        if dish.restaurant_id != group.restaurant_id:
            raise SafetyViolationError(
                f"Dish '{dish.name}' does not belong to '{group.restaurant.name}'.",
                code="MIXED_RESTAURANT_CART",
            )
        avail = validate_dish_availability(dish)
        if not avail.allowed:
            raise SafetyViolationError(avail.message, code=avail.code or "DISH_UNAVAILABLE", reasons=avail.reasons)

        owner = member_by_id.get(gi.member_id)
        if owner is None:
            continue
        owner_diet, owner_allergens = fresh_profiles.get(
            owner.user_id, (owner.diet_snapshot, list(owner.allergens_snapshot or []))
        )
        d_check = validate_dietary_preference(owner_diet, dish)
        if not d_check.allowed:
            raise SafetyViolationError(
                f"{owner.display_name}: {d_check.message}",
                code=d_check.code or "DIET_VIOLATION",
                reasons=d_check.reasons,
            )
        a_check = validate_allergens(owner_allergens, dish)
        if not a_check.allowed:
            raise SafetyViolationError(
                f"{owner.display_name}: {a_check.message}",
                code=a_check.code or "ALLERGEN_VIOLATION",
                reasons=a_check.reasons,
            )

    warnings = _collect_shared_table_warnings(group, active_members, fresh_profiles)
    return active_members, fresh_profiles, warnings


def preview_group_order(
    db: Session,
    host_context: UserContext,
    *,
    group_id: str,
    delivery_address: Optional[str] = None,
) -> GroupOrderPreviewResponse:
    """Host reviews locked group cart and receives a one-time Confirmation token."""
    group = _load_group_full(db, group_id)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    _require_host(group, host_context.user_id)

    if group.status != "LOCKED":
        raise ConflictError(
            "Close (lock) the group order first so participants cannot change items during checkout.",
            code="GROUP_MUST_BE_LOCKED",
        )

    _, _, shared_warnings = _validate_all_group_items_for_checkout(db, group)
    view = serialize_group_order(db, group, host_context)

    settings = get_settings()
    requires_hv = view.total > settings.high_value_order_threshold_inr
    warnings = list(shared_warnings)
    budget_check = validate_budget(view.total, host_context.default_budget, high_value_confirmed=True)
    warnings.extend(w for w in budget_check.warnings if "explicitly approved" not in w.lower())
    if requires_hv:
        warnings.append(
            f"Group order total (₹{view.total}) exceeds ₹{settings.high_value_order_threshold_inr}. "
            "Explicit high-value confirmation is required to place this order."
        )

    snapshot_hash = _compute_group_snapshot_hash(group)
    confirmation, raw_token, expires_at = create_confirmation_record(
        db,
        user_id=host_context.user_id,
        group_order_id=group.id,
        snapshot_hash=snapshot_hash,
        total_amount=view.total,
        requires_high_value_confirm=requires_hv,
    )

    address = (delivery_address or group.delivery_address_snapshot or host_context.delivery_address or f"{group.city_snapshot} City Center").strip()

    return GroupOrderPreviewResponse(
        confirmation_token=raw_token,
        confirmation_id=confirmation.id,
        group_order_id=group.id,
        group_version=group.version,
        restaurant_id=group.restaurant_id,
        restaurant_name=group.restaurant.name,
        delivery_address=address,
        city=group.city_snapshot,
        split_mode=group.split_mode,
        member_shares=view.members,
        subtotal=view.subtotal,
        delivery_fee=view.delivery_fee,
        tax=view.tax,
        total=view.total,
        eta_minutes=view.eta_minutes,
        default_budget=host_context.default_budget,
        exceeds_budget=budget_check.exceeds_budget,
        requires_high_value_confirm=requires_hv,
        warnings=warnings,
        expires_at=expires_at,
    )


def place_group_order(
    db: Session,
    host_context: UserContext,
    *,
    group_id: str,
    confirmation_token: str,
    user_confirmed: bool = False,
    high_value_confirmed: bool = False,
    delivery_address: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> OrderView:
    """Atomically validate confirmation & guardrails, create real Order, and close group order."""
    clean_idem = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    if clean_idem:
        existing_order = db.scalar(
            select(Order)
            .options(joinedload(Order.restaurant), joinedload(Order.items))
            .where(Order.user_id == host_context.user_id, Order.idempotency_key == clean_idem)
        )
        if existing_order is not None:
            return serialize_order(existing_order)

    if not user_confirmed:
        raise ConfirmationRequiredError(
            "Explicit user confirmation (user_confirmed=true) is required before placing a group order.",
            code="USER_CONFIRMATION_REQUIRED",
        )

    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    _require_host(group, host_context.user_id)

    if group.status == "CHECKED_OUT":
        raise ConflictError(
            "This group order has already been checked out.",
            code="GROUP_ALREADY_CHECKED_OUT",
            details={"order_id": group.order_id},
        )
    if group.status != "LOCKED":
        raise ConflictError(
            "Group order must be locked before checkout.",
            code="GROUP_MUST_BE_LOCKED",
        )

    confirmation = verify_pending_confirmation(
        db,
        user_id=host_context.user_id,
        confirmation_token=confirmation_token,
        group_order_id=group.id,
    )

    current_hash = _compute_group_snapshot_hash(group)
    if not constant_time_equals(current_hash, confirmation.cart_snapshot_hash):
        raise ConflictError(
            "Group cart changed after preview. Please preview the group order again before placing it.",
            code="CART_CHANGED_AFTER_PREVIEW",
        )

    _validate_all_group_items_for_checkout(db, group)

    subtotal = sum(gi.dish.price * gi.quantity for gi in group.items)
    pricing = calculate_order_pricing(subtotal)
    budget_check = validate_budget(
        pricing.total,
        host_context.default_budget,
        high_value_confirmed=high_value_confirmed,
    )
    if not budget_check.allowed:
        raise ConfirmationRequiredError(
            budget_check.message,
            code=budget_check.code or "HIGH_VALUE_CONFIRMATION_REQUIRED",
            details={"total": pricing.total, "requires_high_value_confirm": True},
        )

    max_prep = max(gi.dish.prep_minutes for gi in group.items) or DEFAULT_PREP_MINUTES
    eta = calculate_eta(
        prep_minutes=max_prep,
        restaurant_lat=group.restaurant.lat,
        restaurant_lng=group.restaurant.lng,
        user_lat=host_context.lat,
        user_lng=host_context.lng,
        user_city=group.city_snapshot or host_context.city,
        restaurant_city=group.restaurant.city,
    )
    address = (delivery_address or group.delivery_address_snapshot or host_context.delivery_address or f"{group.city_snapshot} City Center").strip()

    # 1. Atomically consume confirmation ID
    hv_flag = bool(budget_check.requires_high_value_confirm and high_value_confirmed)
    consume_confirmation_atomically(
        db,
        confirmation_id=confirmation.id,
        user_id=host_context.user_id,
        high_value_confirmed=hv_flag,
    )

    # 2. Aggregate dish quantities across participants into OrderItems on a real Order
    order = Order(
        user_id=host_context.user_id,
        restaurant_id=group.restaurant_id,
        status="PLACED",
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        tax=pricing.tax,
        total=pricing.total,
        eta_minutes=eta.eta_minutes,
        delivery_address_snapshot=address,
        city_snapshot=group.city_snapshot,
        high_value_confirmed=hv_flag,
        idempotency_key=clean_idem,
    )
    db.add(order)
    db.flush()

    aggregated: Dict[str, tuple[Dish, int]] = {}
    for gi in group.items:
        if gi.dish_id in aggregated:
            d, q = aggregated[gi.dish_id]
            aggregated[gi.dish_id] = (d, q + gi.quantity)
        else:
            aggregated[gi.dish_id] = (gi.dish, gi.quantity)

    for dish, qty in aggregated.values():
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

    # 3. Atomically transition GroupOrder LOCKED -> CHECKED_OUT
    checkout_res = db.execute(
        update(GroupOrder)
        .where(
            GroupOrder.id == group.id,
            GroupOrder.status == "LOCKED",
            GroupOrder.version == group.version,
        )
        .values(
            status="CHECKED_OUT",
            order_id=order.id,
            delivery_address_snapshot=address,
            version=group.version + 1,
        )
    )
    if checkout_res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Group order was already checked out or modified concurrently.",
            code="GROUP_ALREADY_CHECKED_OUT",
        )

    db.commit()

    created = db.scalar(
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order.id)
    )
    return serialize_order(created)  # type: ignore[arg-type]


def cancel_group_order(
    db: Session,
    host_context: UserContext,
    *,
    group_id: str,
    reason: Optional[str] = None,
) -> GroupOrderResponse:
    """Host cancels an OPEN or LOCKED group order and invalidates pending previews."""
    group = _load_group_full(db, group_id, for_update=True)
    if group is None:
        raise NotFoundError("Group order not found", code="GROUP_ORDER_NOT_FOUND")
    _expire_if_needed(db, group)
    _require_host(group, host_context.user_id)

    if group.status not in ("OPEN", "LOCKED"):
        raise ConflictError(
            f"Cannot cancel group order in status '{group.status}'.",
            code="GROUP_ORDER_INVALID_STATE",
        )
    _cancel_pending_group_confirmations(db, group.id)
    group.status = "CANCELLED"
    group.version += 1
    db.add(group)
    db.commit()
    db.expire_all()
    refreshed = _load_group_full(db, group.id)
    assert refreshed is not None
    return serialize_group_order(db, refreshed, host_context)
