"""Pydantic schemas for GET /api/profile and PUT /api/profile."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.constants import normalize_allergens, normalize_city, normalize_diet


class ProfileResponse(BaseModel):
    """Authenticated user profile including dietary, allergen, and budget preferences."""

    user_id: str
    email: str
    full_name: str
    delivery_address: str
    city: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: str
    allergens: List[str]
    default_budget: int
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    """Update payload for PUT /api/profile (partial fields supported cleanly)."""

    full_name: Optional[str] = Field(default=None, max_length=120)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    city: Optional[str] = Field(default=None, max_length=100)
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    diet: Optional[str] = Field(default=None)
    allergens: Optional[List[str]] = Field(default=None)
    default_budget: Optional[int] = Field(default=None, ge=0, le=100000)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = normalize_city(value)
        if not cleaned:
            raise ValueError("city cannot be blank")
        return cleaned
