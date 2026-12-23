"""Order lifecycle simulator advancing active orders step-by-step."""

from __future__ import annotations

import asyncio
import logging
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.session import get_session_factory
from app.models.commerce import Order
from app.services.exceptions import ConflictError, NotFoundError
from app.services.order_service import OrderView, serialize_order

logger = logging.getLogger(__name__)

# Valid forward transitions (strictly linear)
NEXT_ORDER_STATUS: Dict[str, str] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}

ACTIVE_ORDER_STATUSES = tuple(NEXT_ORDER_STATUS.keys())


def advance_order_status(
    db: Session,
    order_id: str,
    *,
    owner_user_id: Optional[str] = None,
) -> OrderView:
    """Advance one order to its next lifecycle state (raises Conflict if terminal)."""
    stmt = (
        select(Order)
        .options(joinedload(Order.restaurant), joinedload(Order.items))
        .where(Order.id == order_id.strip())
    )
    if owner_user_id is not None:
        stmt = stmt.where(Order.user_id == owner_user_id)

    order = db.scalar(stmt)
    if order is None:
        raise NotFoundError("Order not found", code="ORDER_NOT_FOUND")

    next_status = NEXT_ORDER_STATUS.get(order.status)
    if next_status is None:
        raise ConflictError(
            f"Order is already in terminal status '{order.status}' and cannot advance.",
            code="ORDER_TERMINAL_STATUS",
            details={"current_status": order.status},
        )

    order.status = next_status
    db.add(order)
    db.commit()
    db.refresh(order)
    return serialize_order(order)


def tick_active_orders(db: Session) -> List[tuple[str, str, str]]:
    """Advance every non-terminal active order by one step. Returns list of (order_id, from, to)."""
    active_orders = list(
        db.scalars(select(Order).where(Order.status.in_(ACTIVE_ORDER_STATUSES))).all()
    )
    transitions: List[tuple[str, str, str]] = []
    for order in active_orders:
        next_status = NEXT_ORDER_STATUS.get(order.status)
        if next_status:
            prev = order.status
            order.status = next_status
            db.add(order)
            transitions.append((order.id, prev, next_status))
    if transitions:
        db.commit()
    return transitions


async def run_order_simulator_loop(step_seconds: int, stop_event: asyncio.Event) -> None:
    """Background task advancing active orders every `step_seconds` until stopped."""
    interval = max(1, int(step_seconds))
    logger.info("Order simulator started (step_seconds=%s)", interval)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except asyncio.TimeoutError:
            pass

        try:
            session_factory = get_session_factory()
            with session_factory() as db:
                transitions = tick_active_orders(db)
                for oid, prev, nxt in transitions:
                    logger.info("Order %s transitioned %s -> %s", oid, prev, nxt)
        except Exception:
            logger.exception("Order simulator tick failed")
    logger.info("Order simulator stopped")
