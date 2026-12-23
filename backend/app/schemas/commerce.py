"""Pydantic schemas for restaurants, menus, carts, order previews, and orders."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class RestaurantItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class RestaurantSearchResponse(BaseModel):
    items: List[RestaurantItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MenuDishResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    safety_reasons: List[str] = Field(default_factory=list)


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantItemResponse
    dishes: List[MenuDishResponse]
    total_dishes: int


class CartItemAddRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=16)
    quantity: int = Field(default=1, gt=0, le=50)
    special_instructions: str = Field(default="", max_length=300)
    replace_cart: bool = Field(default=False)
    restaurant_id: Optional[str] = Field(default=None, max_length=16)


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50, description="0 removes the item; negative values are rejected.")
    special_instructions: Optional[str] = Field(default=None, max_length=300)


class CartItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: List[str]
    prep_minutes: int
    special_instructions: str


class CartResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cart_id: str
    user_id: str
    restaurant_id: Optional[str]
    restaurant_name: Optional[str]
    restaurant_is_open: Optional[bool]
    items: List[CartItemResponse]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    distance_km: float
    distance_source: str
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    safety_warnings: List[str]


class OrderPreviewRequest(BaseModel):
    delivery_address: Optional[str] = Field(default=None, max_length=500)


class OrderPreviewItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderPreviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    confirmation_token: str
    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    items: List[OrderPreviewItemResponse]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    warnings: List[str]
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=1)
    user_confirmed: bool = Field(default=False)
    high_value_confirmed: bool = Field(default=False)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    allergens: List[str]


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    delivery_address: str
    city: str
    high_value_confirmed: bool
    cancellation_reason: Optional[str]
    items: List[OrderItemResponse]
    created_at: datetime
    updated_at: datetime


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)
