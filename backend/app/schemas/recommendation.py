"""Pydantic schemas for GET /api/recommendations."""

from typing import List, Optional

from pydantic import BaseModel


class TimeContextResponse(BaseModel):
    meal_slot: str
    label: str
    local_time_ist: str
    hour_ist: int


class WeatherContextResponse(BaseModel):
    city: str
    condition: str
    label: str
    temp_c: Optional[float] = None
    weather_code: Optional[int] = None
    source: str
    available: bool


class RecommendedDishResponse(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    price: int
    estimated_total: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    prep_minutes: int
    dish_rating: float
    restaurant_rating: float
    eta_minutes: int
    tag_label: str
    reason: str
    score: float


class RecommendationsResponse(BaseModel):
    city: str
    time_context: TimeContextResponse
    weather: WeatherContextResponse
    budget_applied: Optional[int] = None
    diet_applied: Optional[str] = None
    allergens_applied: List[str]
    items: List[RecommendedDishResponse]
