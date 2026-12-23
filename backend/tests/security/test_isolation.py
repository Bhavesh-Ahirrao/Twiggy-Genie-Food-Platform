"""Security tests verifying strict cross-user data isolation."""

from sqlalchemy import select

from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Order


def test_profile_updates_are_strictly_isolated_between_users(client):
    t1 = client.post(
        "/api/auth/signup",
        json={"email": "user1@example.com", "password": "Password123!", "city": "Pune", "diet": "veg"},
    ).json()["access_token"]
    t2 = client.post(
        "/api/auth/signup",
        json={"email": "user2@example.com", "password": "Password123!", "city": "Delhi", "diet": "nonveg"},
    ).json()["access_token"]

    u2_id = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"}).json()["id"]

    # User 1 attempts to pass user_id of User 2 in update body (ignored; only own profile updated)
    client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {t1}"},
        json={"user_id": u2_id, "diet": "jain", "city": "Mumbai", "allergens": ["soy"]},
    )

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"}).json()
    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"}).json()
    assert p1["diet"] == "jain" and p1["city"] == "Mumbai" and p1["allergens"] == ["soy"]
    assert p2["diet"] == "nonveg" and p2["city"] == "Delhi" and p2["allergens"] == []


def test_eval_users_isolated_from_regular_users(client):
    eval_tok = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["dairy"], "city": "Chennai", "budget": 300},
    ).json()["token"]
    reg_tok = client.post(
        "/api/auth/signup",
        json={"email": "reg@example.com", "password": "Password123!", "diet": "nonveg", "city": "Mumbai"},
    ).json()["access_token"]

    pe = client.get("/api/profile", headers={"Authorization": f"Bearer {eval_tok}"}).json()
    pr = client.get("/api/profile", headers={"Authorization": f"Bearer {reg_tok}"}).json()
    assert pe["user_id"] != pr["user_id"]
    assert pe["diet"] == "jain" and pr["diet"] == "nonveg"


def test_cart_and_order_owned_by_single_user_in_schema(db_session):
    assert Cart.user_id.property.columns[0].nullable is False
    assert Cart.user_id.property.columns[0].unique is True
    assert Order.user_id.property.columns[0].nullable is False
    assert CartItem.cart_id.property.columns[0].nullable is False
    assert Dish.restaurant_id.property.columns[0].nullable is False
    assert Restaurant.id.property.columns[0].primary_key is True
