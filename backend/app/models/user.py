"""User authentication and preference profile models."""

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, generate_uuid

if TYPE_CHECKING:
    from app.models.commerce import Cart, Confirmation, Order
    from app.models.conversation import Conversation


class User(TimestampMixin, Base):
    """Authenticated user account (regular or fresh evaluation user)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    # Incremented on logout to revoke previously issued JWTs immediately
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    profile: Mapped["UserProfile"] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    cart: Mapped[Optional["Cart"]] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    orders: Mapped[List["Order"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    confirmations: Mapped[List["Confirmation"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    conversations: Mapped[List["Conversation"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserProfile(TimestampMixin, Base):
    """Normalized dietary, allergen, location, and budget preferences for one user."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'nonveg', 'jain', 'eggetarian')",
            name="valid_diet",
        ),
        CheckConstraint("default_budget >= 0", name="non_negative_budget"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(100), default="Bengaluru", index=True, nullable=False)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    diet: Mapped[str] = mapped_column(String(20), default="veg", nullable=False)
    allergens: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    default_budget: Mapped[int] = mapped_column(Integer, default=500, nullable=False)

    user: Mapped["User"] = relationship(back_populates="profile")
