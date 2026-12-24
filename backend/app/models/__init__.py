"""Export all ORM models so SQLAlchemy metadata & Alembic discover every table."""

from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Confirmation, Order, OrderItem
from app.models.conversation import Conversation, Message
from app.models.group_order import GroupOrder, GroupOrderItem, GroupOrderMember
from app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "Confirmation",
    "Conversation",
    "Message",
    "GroupOrder",
    "GroupOrderMember",
    "GroupOrderItem",
]
