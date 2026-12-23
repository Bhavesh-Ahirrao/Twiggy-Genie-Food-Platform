"""Restaurant discovery and menu API routes (/api/restaurants)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_optional_user_context
from app.db.session import get_db
from app.schemas.commerce import (
    MenuDishResponse,
    RestaurantItemResponse,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
)
from app.services.auth_service import UserContext
from app.services.catalog_service import get_restaurant_menu, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants & Menus"])


@router.get("", response_model=RestaurantSearchResponse)
def list_restaurants(
    city: Optional[str] = Query(default=None, description="Filter by city (e.g. Bengaluru, Pune, Mumbai)"),
    cuisine: Optional[str] = Query(default=None, description="Filter by cuisine (e.g. South Indian, Biryani)"),
    q: Optional[str] = Query(default=None, description="Search keyword matching name, cuisine, or description"),
    veg: Optional[bool] = Query(default=None, description="Filter by vegetarian dish availability"),
    nonveg: Optional[bool] = Query(default=None, description="Filter by non-vegetarian dish availability"),
    jain: Optional[bool] = Query(default=None, description="Filter by Jain-friendly dish availability"),
    max_price: Optional[int] = Query(default=None, gt=0, description="Maximum dish price in INR"),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0, description="Minimum restaurant rating"),
    max_eta: Optional[int] = Query(default=None, gt=0, description="Maximum delivery ETA in minutes"),
    is_open: Optional[bool] = Query(default=None, description="Filter by open/closed status"),
    sort_by: str = Query(default="rating", pattern="^(rating|eta|price|price_band|name)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user_context: Optional[UserContext] = Depends(get_optional_user_context),
    db: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    """Search and filter restaurants backed by the imported catalog and deterministic ETA."""
    effective_city = city if city is not None else (user_context.city if user_context else None)
    result = search_restaurants(
        db,
        city=effective_city,
        cuisine=cuisine,
        query=q,
        has_veg=veg,
        has_nonveg=nonveg,
        has_jain=jain,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        is_open=is_open,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
        user_context=user_context,
    )
    return RestaurantSearchResponse(
        items=[RestaurantItemResponse.model_validate(item) for item in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get("/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def read_restaurant_menu(
    restaurant_id: str,
    q: Optional[str] = Query(default=None, description="Filter dishes by name keyword"),
    diet: Optional[str] = Query(default=None, description="Filter dishes by diet (veg, nonveg, jain, eggetarian)"),
    max_price: Optional[int] = Query(default=None, gt=0, description="Maximum dish price in INR"),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5, description="Maximum spice level (0..5)"),
    only_available: bool = Query(default=False, description="Only return available dishes"),
    safe_only: bool = Query(default=False, description="When authenticated, hide unsafe dishes"),
    user_context: Optional[UserContext] = Depends(get_optional_user_context),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    """Retrieve a restaurant's menu with full metadata and optional per-user safety badges."""
    menu = get_restaurant_menu(
        db,
        restaurant_id,
        query=q,
        diet=diet,
        max_price=max_price,
        max_spice=max_spice,
        only_available=only_available,
        safe_only=safe_only,
        user_context=user_context,
    )
    return RestaurantMenuResponse(
        restaurant=RestaurantItemResponse.model_validate(menu.restaurant),
        dishes=[MenuDishResponse.model_validate(d) for d in menu.dishes],
        total_dishes=menu.total_dishes,
    )
