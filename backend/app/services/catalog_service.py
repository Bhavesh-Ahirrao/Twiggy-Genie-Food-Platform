"""Restaurant search, filtering, ETA enrichment, and menu retrieval services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.constants import normalize_city, normalize_diet
from app.models.catalog import Dish, Restaurant
from app.services.auth_service import UserContext
from app.services.eta import DEFAULT_PREP_MINUTES, ETAResult, calculate_eta
from app.services.exceptions import NotFoundError
from app.services.safety import validate_allergens, validate_dietary_preference


@dataclass
class RestaurantSearchItem:
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    min_dish_price: int
    avg_dish_price: int
    avg_prep_minutes: int
    eta_minutes: int
    distance_km: float
    distance_source: str
    has_veg: bool
    has_nonveg: bool
    has_egg: bool
    has_jain: bool


@dataclass
class RestaurantSearchResult:
    items: List[RestaurantSearchItem]
    total: int
    page: int
    page_size: int
    total_pages: int


@dataclass
class MenuDishItem:
    id: str
    restaurant_id: str
    name: str
    description: str
    price: int
    cuisine: str
    ingredients: List[str]
    veg_type: str
    dietary_classification: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    prep_minutes: int
    rating: float
    is_available: bool
    is_safe_for_user: Optional[bool] = None
    safety_reasons: List[str] = None  # type: ignore[assignment]


@dataclass
class MenuResult:
    restaurant: RestaurantSearchItem
    dishes: List[MenuDishItem]
    total_dishes: int


def _compute_restaurant_stats(dishes: List[Dish]) -> Dict[str, object]:
    available = [d for d in dishes if d.is_available]
    pool = available if available else dishes
    if not pool:
        return {
            "min_price": 0,
            "avg_price": 0,
            "avg_prep": DEFAULT_PREP_MINUTES,
            "has_veg": False,
            "has_nonveg": False,
            "has_egg": False,
            "has_jain": False,
        }
    return {
        "min_price": min(d.price for d in pool),
        "avg_price": round(sum(d.price for d in pool) / len(pool)),
        "avg_prep": max(1, round(sum(d.prep_minutes for d in pool) / len(pool))),
        "has_veg": any(d.veg_type == "veg" for d in pool),
        "has_nonveg": any(d.veg_type == "nonveg" for d in pool),
        "has_egg": any(d.veg_type == "egg" for d in pool),
        "has_jain": any(d.veg_type == "veg" and d.jain_friendly for d in pool),
    }


def _build_restaurant_item(
    restaurant: Restaurant,
    dishes: List[Dish],
    user_context: Optional[UserContext] = None,
    fallback_city: Optional[str] = None,
) -> RestaurantSearchItem:
    stats = _compute_restaurant_stats(dishes)
    eta: ETAResult = calculate_eta(
        prep_minutes=int(stats["avg_prep"]),
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_context.lat if user_context else None,
        user_lng=user_context.lng if user_context else None,
        user_city=(user_context.city if user_context else fallback_city),
        restaurant_city=restaurant.city,
    )
    return RestaurantSearchItem(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        min_dish_price=int(stats["min_price"]),
        avg_dish_price=int(stats["avg_price"]),
        avg_prep_minutes=int(stats["avg_prep"]),
        eta_minutes=eta.eta_minutes,
        distance_km=eta.distance_km,
        distance_source=eta.distance_source,
        has_veg=bool(stats["has_veg"]),
        has_nonveg=bool(stats["has_nonveg"]),
        has_egg=bool(stats["has_egg"]),
        has_jain=bool(stats["has_jain"]),
    )


def search_restaurants(
    db: Session,
    *,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    has_veg: Optional[bool] = None,
    has_nonveg: Optional[bool] = None,
    has_jain: Optional[bool] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta: Optional[int] = None,
    is_open: Optional[bool] = None,
    sort_by: str = "rating",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 20,
    user_context: Optional[UserContext] = None,
) -> RestaurantSearchResult:
    """Search restaurants backed directly by PostgreSQL/SQLite catalog tables."""
    stmt = select(Restaurant).options(selectinload(Restaurant.dishes))

    effective_city = normalize_city(city) if city is not None else None
    if effective_city:
        stmt = stmt.where(func.lower(Restaurant.city) == effective_city.lower())

    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())

    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))

    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)

    if query:
        pattern = f"%{query.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Restaurant.name).like(pattern)
            | func.lower(Restaurant.cuisine).like(pattern)
            | func.lower(Restaurant.description).like(pattern)
        )

    restaurants = list(db.scalars(stmt).all())

    results: List[RestaurantSearchItem] = []
    for rest in restaurants:
        available_dishes = [d for d in rest.dishes if d.is_available]

        # Apply dish-availability filters accurately against actual menu items
        if has_veg is True and not any(d.veg_type == "veg" for d in available_dishes):
            continue
        if has_veg is False and any(d.veg_type == "veg" for d in available_dishes):
            continue
        if has_nonveg is True and not any(d.veg_type == "nonveg" for d in available_dishes):
            continue
        if has_nonveg is False and any(d.veg_type == "nonveg" for d in available_dishes):
            continue
        if has_jain is True and not any(
            d.veg_type == "veg" and d.jain_friendly for d in available_dishes
        ):
            continue
        if has_jain is False and any(
            d.veg_type == "veg" and d.jain_friendly for d in available_dishes
        ):
            continue

        if max_price is not None:
            candidate_dishes = available_dishes
            if has_jain is True:
                candidate_dishes = [d for d in candidate_dishes if d.veg_type == "veg" and d.jain_friendly]
            elif has_veg is True and has_nonveg is not True:
                candidate_dishes = [d for d in candidate_dishes if d.veg_type == "veg"]
            elif has_nonveg is True and has_veg is not True:
                candidate_dishes = [d for d in candidate_dishes if d.veg_type == "nonveg"]
            if not any(d.price <= max_price for d in candidate_dishes):
                continue

        item = _build_restaurant_item(
            rest,
            rest.dishes,
            user_context=user_context,
            fallback_city=effective_city or rest.city,
        )

        if max_eta is not None and item.eta_minutes > max_eta:
            continue

        results.append(item)

    # Sorting
    reverse = sort_order.lower() != "asc"
    sort_key_map = {
        "rating": lambda r: (r.rating, -r.eta_minutes),
        "eta": lambda r: (r.eta_minutes, -r.rating),
        "price": lambda r: (r.min_dish_price, -r.rating),
        "price_band": lambda r: (r.price_band, -r.rating),
        "name": lambda r: r.name.lower(),
    }
    key_fn = sort_key_map.get(sort_by.lower(), sort_key_map["rating"])
    results.sort(key=key_fn, reverse=reverse)

    total = len(results)
    safe_page_size = max(1, min(100, int(page_size)))
    total_pages = max(1, (total + safe_page_size - 1) // safe_page_size) if total > 0 else 0
    safe_page = max(1, int(page))
    start = (safe_page - 1) * safe_page_size
    end = start + safe_page_size

    return RestaurantSearchResult(
        items=results[start:end],
        total=total,
        page=safe_page,
        page_size=safe_page_size,
        total_pages=total_pages,
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    query: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
    only_available: bool = False,
    safe_only: bool = False,
    user_context: Optional[UserContext] = None,
) -> MenuResult:
    """Fetch a restaurant and its menu dishes with optional filters & user safety status."""
    restaurant = db.scalar(
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id.strip())
    )
    if restaurant is None:
        raise NotFoundError(
            f"Restaurant '{restaurant_id}' not found",
            code="RESTAURANT_NOT_FOUND",
        )

    rest_item = _build_restaurant_item(
        restaurant,
        restaurant.dishes,
        user_context=user_context,
        fallback_city=restaurant.city,
    )

    diet_filter = normalize_diet(diet) if diet else None
    query_lower = query.strip().lower() if query else None

    dish_items: List[MenuDishItem] = []
    for dish in sorted(restaurant.dishes, key=lambda d: d.id):
        if only_available and not dish.is_available:
            continue
        if max_price is not None and dish.price > max_price:
            continue
        if max_spice is not None and dish.spice_level > max_spice:
            continue
        if query_lower and query_lower not in dish.name.lower():
            continue

        if diet_filter == "jain" and not (dish.veg_type == "veg" and dish.jain_friendly):
            continue
        elif diet_filter == "veg" and dish.veg_type != "veg":
            continue
        elif diet_filter == "eggetarian" and dish.veg_type == "nonveg":
            continue

        is_safe: Optional[bool] = None
        reasons: List[str] = []
        if user_context is not None:
            diet_res = validate_dietary_preference(user_context.diet, dish)
            allergen_res = validate_allergens(user_context.allergens, dish)
            is_safe = diet_res.allowed and allergen_res.allowed and dish.is_available
            if not diet_res.allowed:
                reasons.extend(diet_res.reasons or [diet_res.message])
            if not allergen_res.allowed:
                reasons.extend(allergen_res.reasons or [allergen_res.message])
            if not dish.is_available:
                reasons.append("Currently unavailable")
            if safe_only and not is_safe:
                continue

        diet_class = (
            "veg (jain-friendly)"
            if dish.veg_type == "veg" and dish.jain_friendly
            else dish.veg_type
        )
        dish_items.append(
            MenuDishItem(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                # Official dataset does not include dish descriptions or ingredient lists
                description="",
                price=dish.price,
                cuisine=restaurant.cuisine,
                ingredients=[],
                veg_type=dish.veg_type,
                dietary_classification=diet_class,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens) if isinstance(dish.allergens, list) else [],
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                is_available=dish.is_available,
                is_safe_for_user=is_safe,
                safety_reasons=reasons,
            )
        )

    return MenuResult(
        restaurant=rest_item,
        dishes=dish_items,
        total_dishes=len(dish_items),
    )
