"""Restaurant and Dish catalog models matching the official Twiggy Genie v1 schema."""

from typing import List

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin


class Restaurant(TimestampMixin, Base):
    """Restaurant entity preserving exact official dataset IDs (R001..R120)."""

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating >= 0.0 AND rating <= 5.0", name="valid_rating"),
        CheckConstraint("price_band >= 1 AND price_band <= 4", name="valid_price_band"),
        CheckConstraint("lat >= -90.0 AND lat <= 90.0", name="valid_lat"),
        CheckConstraint("lng >= -180.0 AND lng <= 180.0", name="valid_lng"),
        Index("ix_restaurants_city_open_cuisine", "city", "is_open", "cuisine"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    city: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    cuisine: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, index=True, nullable=False)
    open_hours: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    price_band: Mapped[int] = mapped_column(Integer, index=True, nullable=False)

    dishes: Mapped[List["Dish"]] = relationship(
        back_populates="restaurant",
        cascade="all, delete-orphan",
    )


class Dish(TimestampMixin, Base):
    """Dish entity preserving exact official dataset IDs (D0001..D3000)."""

    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="valid_veg_type"),
        # Dataset audit confirmed spice_level ranges 0..5 (0 for mild/sweet items)
        CheckConstraint("spice_level >= 0 AND spice_level <= 5", name="valid_spice_level"),
        CheckConstraint("price > 0", name="positive_price"),
        CheckConstraint("prep_minutes > 0", name="positive_prep_minutes"),
        CheckConstraint("rating >= 0.0 AND rating <= 5.0", name="valid_rating"),
        Index("ix_dishes_rest_veg_jain", "restaurant_id", "veg_type", "jain_friendly"),
        Index("ix_dishes_price_spice", "price", "spice_level"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    veg_type: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    spice_level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    allergens: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    price: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")
