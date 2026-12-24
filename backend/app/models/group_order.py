"""Normalized group ordering models supporting secure shareable invite links."""

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, generate_uuid

if TYPE_CHECKING:
    from app.models.catalog import Dish, Restaurant
    from app.models.commerce import Order
    from app.models.user import User


class GroupOrder(TimestampMixin, Base):
    """Collaborative single-restaurant group order hosted by one authenticated user."""

    __tablename__ = "group_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN', 'LOCKED', 'CHECKED_OUT', 'CANCELLED', 'EXPIRED')",
            name="valid_status",
        ),
        CheckConstraint(
            "split_mode IN ('BY_ITEM', 'EQUAL')",
            name="valid_split_mode",
        ),
        CheckConstraint("max_members >= 2 AND max_members <= 50", name="valid_max_members"),
        CheckConstraint("version >= 1", name="positive_version"),
        Index("ix_group_orders_host_status", "host_user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    host_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    order_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(120), default="Group Order", nullable=False)
    # Keyed HMAC-SHA256 hash of the opaque shareable invite token (raw token never persisted)
    join_token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="OPEN", index=True, nullable=False)
    split_mode: Mapped[str] = mapped_column(String(20), default="BY_ITEM", nullable=False)
    delivery_address_snapshot: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    city_snapshot: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    max_members: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    # Monotonic version incremented on every mutation for optimistic concurrency control
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    host: Mapped["User"] = relationship()
    restaurant: Mapped["Restaurant"] = relationship()
    order: Mapped[Optional["Order"]] = relationship()
    members: Mapped[List["GroupOrderMember"]] = relationship(
        back_populates="group_order",
        cascade="all, delete-orphan",
    )
    items: Mapped[List["GroupOrderItem"]] = relationship(
        back_populates="group_order",
        cascade="all, delete-orphan",
    )


class GroupOrderMember(TimestampMixin, Base):
    """Authenticated participant belonging to a GroupOrder."""

    __tablename__ = "group_order_members"
    __table_args__ = (
        UniqueConstraint("group_order_id", "user_id", name="uq_group_members_group_user"),
        CheckConstraint("role IN ('HOST', 'MEMBER')", name="valid_role"),
        CheckConstraint("status IN ('JOINED', 'READY', 'LEFT')", name="valid_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    group_order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("group_orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(120), default="Guest", nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="MEMBER", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="JOINED", nullable=False)
    diet_snapshot: Mapped[str] = mapped_column(String(20), default="veg", nullable=False)
    allergens_snapshot: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)

    group_order: Mapped["GroupOrder"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship()
    items: Mapped[List["GroupOrderItem"]] = relationship(
        back_populates="member",
        cascade="all, delete-orphan",
    )


class GroupOrderItem(TimestampMixin, Base):
    """Dish added by one participant inside a GroupOrder."""

    __tablename__ = "group_order_items"
    __table_args__ = (
        UniqueConstraint(
            "group_order_id",
            "member_id",
            "dish_id",
            name="uq_group_items_group_member_dish",
        ),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    group_order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("group_orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    member_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("group_order_members.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    dish_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("dishes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    special_instructions: Mapped[str] = mapped_column(String(300), default="", nullable=False)

    group_order: Mapped["GroupOrder"] = relationship(back_populates="items")
    member: Mapped["GroupOrderMember"] = relationship(back_populates="items")
    dish: Mapped["Dish"] = relationship()
