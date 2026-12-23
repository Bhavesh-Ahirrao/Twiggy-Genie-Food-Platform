"""Pydantic schemas for POST /api/eval/token (AccioJob automated test contract)."""

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.constants import normalize_allergens, normalize_city, normalize_diet


class EvalTokenRequest(BaseModel):
    """Exact input contract for POST /api/eval/token."""

    diet: str
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=100)
    budget: Optional[int] = Field(default=500, ge=0, le=100000)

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
        cleaned = normalize_city(value)
        if not cleaned:
            raise ValueError("city is required")
        return cleaned


class EvalTokenResponse(BaseModel):
    """Exact output contract for POST /api/eval/token."""

    token: str
