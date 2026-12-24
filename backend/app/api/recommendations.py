"""Smart food recommendations API route (/api/recommendations)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_optional_user_context
from app.db.session import get_db
from app.schemas.recommendation import (
    RecommendationsResponse,
    RecommendedDishResponse,
    TimeContextResponse,
    WeatherContextResponse,
)
from app.services.auth_service import UserContext
from app.services.recommendation_service import get_smart_recommendations

router = APIRouter(prefix="/api/recommendations", tags=["Smart Recommendations"])


@router.get("", response_model=RecommendationsResponse)
def read_smart_recommendations(
    city: Optional[str] = Query(
        default=None,
        description="Optional city override; defaults to the authenticated user's profile city.",
    ),
    limit: int = Query(default=6, ge=1, le=20),
    max_budget: Optional[int] = Query(
        default=None,
        gt=0,
        description="Optional total-inclusive budget cap in INR (defaults to profile budget).",
    ),
    user_context: Optional[UserContext] = Depends(get_optional_user_context),
    db: Session = Depends(get_db),
) -> RecommendationsResponse:
    """Return time-of-day and weather-aware recommendations from the real catalog."""
    result = get_smart_recommendations(
        db,
        city=city,
        user_context=user_context,
        limit=limit,
        max_budget=max_budget,
    )
    return RecommendationsResponse(
        city=result.city,
        time_context=TimeContextResponse(
            meal_slot=result.time_context.meal_slot,
            label=result.time_context.label,
            local_time_ist=result.time_context.local_time_ist,
            hour_ist=result.time_context.hour_ist,
        ),
        weather=WeatherContextResponse(
            city=result.weather.city,
            condition=result.weather.condition,
            label=result.weather.label,
            temp_c=result.weather.temp_c,
            weather_code=result.weather.weather_code,
            source=result.weather.source,
            available=result.weather.available,
        ),
        budget_applied=result.budget_applied,
        diet_applied=result.diet_applied,
        allergens_applied=result.allergens_applied,
        items=[
            RecommendedDishResponse(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                restaurant_id=item.restaurant_id,
                restaurant_name=item.restaurant_name,
                city=item.city,
                cuisine=item.cuisine,
                price=item.price,
                estimated_total=item.estimated_total,
                veg_type=item.veg_type,
                jain_friendly=item.jain_friendly,
                spice_level=item.spice_level,
                allergens=item.allergens,
                prep_minutes=item.prep_minutes,
                dish_rating=item.dish_rating,
                restaurant_rating=item.restaurant_rating,
                eta_minutes=item.eta_minutes,
                tag_label=item.tag_label,
                reason=item.reason,
                score=item.score,
            )
            for item in result.items
        ],
    )
