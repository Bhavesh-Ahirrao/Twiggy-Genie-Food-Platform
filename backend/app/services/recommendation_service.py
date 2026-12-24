"""Smart, safety-filtered food recommendations grounded strictly in the real catalog."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.constants import normalize_city
from app.models.catalog import Dish, Restaurant
from app.services.auth_service import UserContext
from app.services.eta import calculate_eta
from app.services.pricing import calculate_order_pricing
from app.services.safety import (
    validate_allergens,
    validate_dietary_preference,
    validate_dish_availability,
    validate_restaurant_status,
)
from app.services.weather_service import (
    TimeContext,
    WeatherSnapshot,
    classify_time_of_day,
    fetch_weather_sync,
)

# Deterministic keyword/cuisine affinities using ONLY real dataset cuisines & dish words
_TIME_CUISINE_BOOST: Dict[str, Dict[str, int]] = {
    "morning": {"South Indian": 28, "Healthy": 22, "Street Food": 10},
    "afternoon": {"North Indian": 25, "Biryani": 24, "South Indian": 20, "Healthy": 18, "Seafood": 14},
    "evening": {"Street Food": 28, "Chinese": 20, "Desserts": 18, "South Indian": 12},
    "night": {"North Indian": 25, "Biryani": 26, "Chinese": 22, "Seafood": 16, "Desserts": 14},
}

_TIME_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "morning": ("idli", "dosa", "poha", "upma", "paratha", "uttapam", "pongal", "vada", "coffee", "tea", "chai", "breakfast", "oat", "smoothie", "bowl", "khichdi"),
    "afternoon": ("thali", "biryani", "rice", "curry", "dal", "pulao", "roti", "naan", "bowl", "combo", "meal", "salad", "paneer"),
    "evening": ("chaat", "samosa", "pakora", "momos", "tikki", "bhel", "pav", "vada", "roll", "fries", "noodles", "tea", "chai", "coffee", "lassi", "shake", "juice", "cake", "brownie", "pastry", "ice cream", "sandwich"),
    "night": ("biryani", "tikka", "curry", "masala", "kadai", "korma", "fried rice", "noodles", "manchurian", "kebab", "thali", "combo", "pulao", "soup"),
}

_WEATHER_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "rainy": ("soup", "tea", "chai", "coffee", "pakora", "samosa", "bhaji", "chaat", "momos", "vada", "tikki", "manchurian", "noodles", "roll", "hot", "masala", "bhurji", "kadai"),
    "hot": ("cold", "iced", "lassi", "shake", "smoothie", "juice", "mojito", "lemon", "ice cream", "kulfi", "rabri", "falooda", "salad", "bowl", "raita", "curd", "fruit", "yogurt", "chaas", "buttermilk"),
    "cold": ("soup", "tea", "chai", "coffee", "hot", "biryani", "kadai", "curry", "masala", "dal", "korma", "nihari", "pulao", "khichdi", "paratha", "momos", "noodles", "manchurian", "tikka"),
    "pleasant": ("biryani", "dosa", "paneer", "bowl", "combo", "thali"),
}

_WEATHER_CUISINE_BOOST: Dict[str, Dict[str, int]] = {
    "rainy": {"Street Food": 26, "Chinese": 20, "South Indian": 14, "North Indian": 12},
    "hot": {"Healthy": 26, "Desserts": 24, "South Indian": 12},
    "cold": {"North Indian": 24, "Biryani": 22, "Chinese": 20, "Street Food": 14},
    "pleasant": {"South Indian": 10, "North Indian": 10, "Biryani": 10, "Healthy": 10},
}


@dataclass
class RecommendedDishView:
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


@dataclass
class RecommendationsResult:
    city: str
    time_context: TimeContext
    weather: WeatherSnapshot
    budget_applied: Optional[int]
    diet_applied: Optional[str]
    allergens_applied: List[str]
    items: List[RecommendedDishView]


def _score_dish(
    dish: Dish,
    restaurant: Restaurant,
    time_ctx: TimeContext,
    weather: WeatherSnapshot,
    eta_minutes: int,
) -> Tuple[float, str, str]:
    """Return (score, short_tag_label, concise_reason) strictly from real dish attributes."""
    name_low = dish.name.lower()
    score = 0.0
    matched_weather = False
    matched_time = False

    # Time-of-day scoring
    time_cuisine = _TIME_CUISINE_BOOST.get(time_ctx.meal_slot, {}).get(restaurant.cuisine, 0)
    score += time_cuisine
    if any(kw in name_low for kw in _TIME_KEYWORDS.get(time_ctx.meal_slot, ())):
        score += 22
        matched_time = True
    elif time_cuisine >= 20:
        matched_time = True

    if time_ctx.meal_slot == "morning" and dish.spice_level <= 2:
        score += 8
    elif time_ctx.meal_slot == "night" and dish.prep_minutes <= 25:
        score += 6

    # Weather scoring (skipped gracefully when weather is unavailable)
    if weather.available and weather.condition in _WEATHER_KEYWORDS:
        w_cuisine = _WEATHER_CUISINE_BOOST.get(weather.condition, {}).get(restaurant.cuisine, 0)
        score += w_cuisine
        if any(kw in name_low for kw in _WEATHER_KEYWORDS[weather.condition]):
            score += 26
            matched_weather = True
        elif w_cuisine >= 20:
            matched_weather = True

        if weather.condition == "rainy" and dish.spice_level >= 2:
            score += 8
        elif weather.condition == "hot" and dish.spice_level <= 1:
            score += 12
        elif weather.condition == "cold" and dish.spice_level >= 2:
            score += 8

    # Quality & delivery speed signals
    score += dish.rating * 6.0 + restaurant.rating * 4.0
    score += max(0.0, (60.0 - min(eta_minutes, 60)) * 0.25)

    # Human-readable tag label & concise explanation
    if weather.available and matched_weather:
        if weather.condition == "rainy":
            tag_label = "Perfect for rainy weather"
            reason = (
                f"Hot, comforting {restaurant.cuisine} pick for rainy weather"
                + (f" ({weather.temp_c}°C)" if weather.temp_c is not None else "")
            )
        elif weather.condition == "hot":
            tag_label = "Cool pick for hot weather"
            reason = (
                f"Light, refreshing option ideal for warm weather"
                + (f" ({weather.temp_c}°C)" if weather.temp_c is not None else "")
            )
        elif weather.condition == "cold":
            tag_label = "Warm pick for cool weather"
            reason = (
                f"Warm, hearty {restaurant.cuisine} dish for cool weather"
                + (f" ({weather.temp_c}°C)" if weather.temp_c is not None else "")
            )
        else:
            tag_label = time_ctx.label
            reason = f"Popular {restaurant.cuisine} pick for {time_ctx.label.lower()}"
    elif matched_time:
        tag_label = time_ctx.label
        reason = f"Great {restaurant.cuisine} choice for {time_ctx.label.lower()} ({time_ctx.local_time_ist})"
    else:
        tag_label = time_ctx.label
        reason = f"Top-rated open {restaurant.cuisine} dish for {time_ctx.label.lower()}"

    return round(score, 2), tag_label, reason


def get_smart_recommendations(
    db: Session,
    *,
    city: Optional[str] = None,
    user_context: Optional[UserContext] = None,
    limit: int = 8,
    max_budget: Optional[int] = None,
    now_override: Optional[datetime] = None,
    weather_override: Optional[WeatherSnapshot] = None,
) -> RecommendationsResult:
    """Return diet/allergen/budget/open-safe real dish recommendations for time + weather."""
    effective_city = normalize_city(city or (user_context.city if user_context else None)) or "Bengaluru"
    time_ctx = classify_time_of_day(now_override)
    weather = (
        weather_override
        if weather_override is not None
        else fetch_weather_sync(
            city=effective_city,
            lat=user_context.lat if user_context and city is None else None,
            lng=user_context.lng if user_context and city is None else None,
        )
    )

    effective_budget: Optional[int] = None
    if max_budget is not None and max_budget > 0:
        effective_budget = int(max_budget)
    elif user_context is not None and user_context.default_budget > 0:
        effective_budget = int(user_context.default_budget)

    stmt = (
        select(Dish)
        .join(Restaurant)
        .options(joinedload(Dish.restaurant))
        .where(
            func.lower(Restaurant.city) == effective_city.lower(),
            Restaurant.is_open.is_(True),
            Dish.is_available.is_(True),
        )
    )
    dishes = list(db.scalars(stmt).all())

    eta_cache: Dict[str, Tuple[int, int]] = {}
    scored: List[RecommendedDishView] = []

    for dish in dishes:
        rest = dish.restaurant
        # Authoritative safety checks BEFORE considering any dish for recommendation
        if not validate_restaurant_status(rest).allowed:
            continue
        if not validate_dish_availability(dish).allowed:
            continue

        if user_context is not None:
            if not validate_dietary_preference(user_context.diet, dish).allowed:
                continue
            if not validate_allergens(user_context.allergens, dish).allowed:
                continue

        pricing = calculate_order_pricing(dish.price)
        if effective_budget is not None and pricing.total > effective_budget:
            continue

        eta_key = f"{rest.id}:{dish.prep_minutes}"
        if eta_key not in eta_cache:
            eta = calculate_eta(
                prep_minutes=dish.prep_minutes,
                restaurant_lat=rest.lat,
                restaurant_lng=rest.lng,
                user_lat=user_context.lat if user_context and city is None else None,
                user_lng=user_context.lng if user_context and city is None else None,
                user_city=effective_city,
                restaurant_city=rest.city,
            )
            eta_cache[eta_key] = (eta.eta_minutes, 0)
        eta_minutes = eta_cache[eta_key][0]

        score, tag_label, reason = _score_dish(dish, rest, time_ctx, weather, eta_minutes)
        if user_context is not None:
            reason = f"{reason} · Safe for your {user_context.diet} profile"

        scored.append(
            RecommendedDishView(
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                price=dish.price,
                estimated_total=pricing.total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens) if isinstance(dish.allergens, list) else [],
                prep_minutes=dish.prep_minutes,
                dish_rating=dish.rating,
                restaurant_rating=rest.rating,
                eta_minutes=eta_minutes,
                tag_label=tag_label,
                reason=reason,
                score=score,
            )
        )

    scored.sort(key=lambda x: (-x.score, -x.dish_rating, x.eta_minutes, x.dish_id))

    # Diversify results: at most 2 dishes per restaurant so recommendations span multiple kitchens
    safe_limit = max(1, min(20, int(limit)))
    diverse: List[RecommendedDishView] = []
    rest_counts: Dict[str, int] = {}
    for item in scored:
        cnt = rest_counts.get(item.restaurant_id, 0)
        if cnt >= 2:
            continue
        diverse.append(item)
        rest_counts[item.restaurant_id] = cnt + 1
        if len(diverse) >= safe_limit:
            break

    # If diversity cap left fewer than requested, top up from remaining safe scored dishes
    if len(diverse) < safe_limit:
        chosen_ids = {d.dish_id for d in diverse}
        for item in scored:
            if item.dish_id in chosen_ids:
                continue
            diverse.append(item)
            if len(diverse) >= safe_limit:
                break

    return RecommendationsResult(
        city=effective_city,
        time_context=time_ctx,
        weather=weather,
        budget_applied=effective_budget,
        diet_applied=user_context.diet if user_context else None,
        allergens_applied=list(user_context.allergens) if user_context else [],
        items=diverse,
    )
