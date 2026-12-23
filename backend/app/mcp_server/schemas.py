"""Typed Pydantic output schemas for all 8 Twiggy Genie MCP tools."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RestaurantSummaryMCP(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    min_dish_price: int
    avg_dish_price: int
    eta_minutes: int
    distance_km: float
    distance_source: str
    has_veg: bool
    has_nonveg: bool
    has_egg: bool
    has_jain: bool


class SearchRestaurantsOutput(BaseModel):
    total: int
    applied_filters: Dict[str, Any]
    restaurants: List[RestaurantSummaryMCP]


class MenuRestaurantInfoMCP(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int


class MenuDishMCP(BaseModel):
    id: str
    name: str
    price: int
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
    safety_reasons: List[str] = Field(default_factory=list)


class GetMenuOutput(BaseModel):
    restaurant: MenuRestaurantInfoMCP
    total_dishes: int
    dishes: List[MenuDishMCP]


class CartItemMCP(BaseModel):
    item_id: str
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    jain_friendly: bool = False
    allergens: List[str]


class CartDetailsMCP(BaseModel):
    cart_id: str
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    items: List[CartItemMCP]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int


class CartValidationMCP(BaseModel):
    allowed: bool
    diet_checked: str
    allergens_checked: List[str]
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    warnings: List[str]


class AddToCartOutput(BaseModel):
    cart: CartDetailsMCP
    validation: CartValidationMCP


class ViewCartOutput(BaseModel):
    cart_id: str
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    items: List[CartItemMCP]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    safety_warnings: List[str]


class OrderLineItemMCP(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class PreviewOrderOutput(BaseModel):
    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    city: str
    items: List[OrderLineItemMCP]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    warnings: List[str]
    expires_at: str


class PlaceOrderOutput(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: List[OrderLineItemMCP]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    high_value_confirmed: bool
    created_at: str


class StatusHistoryEntryMCP(BaseModel):
    status: str
    reached: bool
    timestamp: Optional[str] = None


class TrackOrderOutput(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: List[OrderLineItemMCP]
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    status_history: List[StatusHistoryEntryMCP]
    created_at: str
    updated_at: str


class CancelOrderOutput(BaseModel):
    order_id: str
    cancelled: bool
    status: str
    cancellation_reason: Optional[str] = None
    message: str
