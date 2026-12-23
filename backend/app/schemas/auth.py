"""Pydantic schemas for authentication endpoints."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.constants import normalize_allergens, normalize_city, normalize_diet


class SignupRequest(BaseModel):
    """Payload for POST /api/auth/signup."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)
    delivery_address: str = Field(default="", max_length=500)
    city: str = Field(default="Bengaluru", max_length=100)
    diet: str = Field(default="veg")
    allergens: List[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=0, le=100000)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: List[str]) -> List[str]:
        return normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        return normalize_city(value) or "Bengaluru"


class LoginRequest(BaseModel):
    """Payload for POST /api/auth/login."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class UserSummaryResponse(BaseModel):
    """Safe public representation of a user (never exposes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    is_active: bool
    is_eval: bool
    created_at: datetime


class AuthTokenResponse(BaseModel):
    """Response returned on successful signup or login."""

    access_token: str
    token_type: str = "bearer"
    user: UserSummaryResponse


class LogoutResponse(BaseModel):
    """Response returned on POST /api/auth/logout."""

    message: str = "Logged out successfully"
