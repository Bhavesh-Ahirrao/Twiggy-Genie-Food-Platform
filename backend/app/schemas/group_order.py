"""Pydantic schemas for collaborative Group Ordering APIs (/api/group-orders)."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class GroupOrderCreateRequest(BaseModel):
    restaurant_id: str = Field(..., min_length=1, max_length=16)
    title: str = Field(default="Group Order", min_length=1, max_length=120)
    split_mode: str = Field(default="BY_ITEM", pattern="^(BY_ITEM|EQUAL)$")
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    max_members: int = Field(default=10, ge=2, le=50)
    expires_in_minutes: int = Field(default=120, ge=15, le=1440)


class GroupOrderJoinRequest(BaseModel):
    invite_token: str = Field(..., min_length=8, max_length=256)
    display_name: Optional[str] = Field(default=None, max_length=120)


class GroupItemAddRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=16)
    quantity: int = Field(default=1, gt=0, le=50)
    special_instructions: str = Field(default="", max_length=300)
    expected_version: Optional[int] = Field(default=None, ge=1)


class GroupItemUpdateRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50, description="0 removes the item; negatives rejected.")
    special_instructions: Optional[str] = Field(default=None, max_length=300)
    expected_version: Optional[int] = Field(default=None, ge=1)


class GroupReadyRequest(BaseModel):
    ready: bool = Field(default=True)


class GroupOrderPreviewRequest(BaseModel):
    delivery_address: Optional[str] = Field(default=None, max_length=500)


class GroupPlaceOrderRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=1)
    user_confirmed: bool = Field(default=False)
    high_value_confirmed: bool = Field(default=False)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)


class GroupOrderCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)


class GroupInvitePreviewResponse(BaseModel):
    """Non-PII invitation metadata displayed before a friend joins."""

    title: str
    restaurant_id: str
    restaurant_name: str
    restaurant_cuisine: str
    restaurant_is_open: bool
    city: str
    status: str
    member_count: int
    max_members: int
    expires_at: datetime
    is_expired: bool
    is_joinable: bool


class GroupOrderItemResponse(BaseModel):
    id: str
    member_id: str
    member_user_id: str
    member_display_name: str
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


class GroupMemberShareResponse(BaseModel):
    member_id: str
    user_id: str
    display_name: str
    role: str
    status: str
    diet: str
    items_subtotal: int
    delivery_share: int
    tax_share: int
    total_share: int
    item_count: int
    items: List[GroupOrderItemResponse]


class GroupOrderSummaryResponse(BaseModel):
    id: str
    title: str
    restaurant_id: str
    restaurant_name: str
    city: str
    status: str
    my_role: str
    member_count: int
    item_count: int
    total: int
    order_id: Optional[str] = None
    expires_at: datetime
    updated_at: datetime


class GroupOrderResponse(BaseModel):
    id: str
    title: str
    host_user_id: str
    my_user_id: str
    my_role: str
    my_member_id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_cuisine: str
    restaurant_is_open: bool
    city: str
    delivery_address: str
    status: str
    split_mode: str
    max_members: int
    version: int
    order_id: Optional[str] = None
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    safety_warnings: List[str]
    members: List[GroupMemberShareResponse]
    expires_at: datetime
    is_expired: bool
    created_at: datetime
    updated_at: datetime


class GroupOrderCreatedResponse(BaseModel):
    group: GroupOrderResponse
    invite_token: str
    invite_path: str


class GroupOrderPreviewResponse(BaseModel):
    confirmation_token: str
    confirmation_id: str
    group_order_id: str
    group_version: int
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    city: str
    split_mode: str
    member_shares: List[GroupMemberShareResponse]
    subtotal: int
    delivery_fee: int
    tax: int
    total: int
    eta_minutes: int
    default_budget: int
    exceeds_budget: bool
    requires_high_value_confirm: bool
    warnings: List[str]
    expires_at: datetime
