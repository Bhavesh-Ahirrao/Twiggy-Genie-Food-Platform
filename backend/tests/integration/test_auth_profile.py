"""Integration tests for signup, login, logout, JWT auth, and user profile APIs."""

from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.core.config import get_settings
from app.models.user import User


def _signup(client, email="alice@example.com", password="StrongPassword123!", **extra):
    payload = {"email": email, "password": password, **extra}
    return client.post("/api/auth/signup", json=payload)


def test_signup_creates_user_and_profile_without_exposing_password(client, db_session):
    resp = _signup(
        client,
        email="Alice@Example.com",
        password="StrongPassword123!",
        full_name="Alice Rao",
        delivery_address="12 MG Road",
        city="Pune",
        diet="veg",
        allergens=["Peanuts", "Dairy"],
        default_budget=600,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == "alice@example.com"
    assert "password_hash" not in body["user"]
    assert "password" not in body["user"]

    # Password in DB must be Argon2id hashed, never plain text
    user = db_session.scalar(select(User).where(User.email == "alice@example.com"))
    assert user is not None
    assert user.password_hash != "StrongPassword123!"
    assert user.password_hash.startswith("$argon2")

    # Profile is created automatically with normalized fields
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    prof_resp = client.get("/api/profile", headers=headers)
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    assert prof["full_name"] == "Alice Rao"
    assert prof["city"] == "Pune"
    assert prof["diet"] == "veg"
    assert prof["allergens"] == ["dairy", "peanut"]
    assert prof["default_budget"] == 600
    assert prof["lat"] is not None and prof["lng"] is not None


def test_duplicate_signup_returns_conflict(client):
    first = _signup(client, email="dup@example.com")
    assert first.status_code == 201
    second = _signup(client, email="DUP@example.com")
    assert second.status_code == 409


def test_login_valid_and_invalid_credentials(client):
    _signup(client, email="bob@example.com", password="CorrectHorseBattery1!")

    ok = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "CorrectHorseBattery1!"},
    )
    assert ok.status_code == 200
    token = ok.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "bob@example.com"

    wrong_pw = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword999!"},
    )
    assert wrong_pw.status_code == 401

    unknown = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "CorrectHorseBattery1!"},
    )
    assert unknown.status_code == 401


def test_logout_revokes_existing_jwt(client):
    resp = _signup(client, email="charlie@example.com")
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 200

    # Token is now invalidated server-side
    after = client.get("/api/auth/me", headers=headers)
    assert after.status_code == 401


def test_profile_update_and_validation(client):
    resp = _signup(client, email="dana@example.com", diet="veg", city="Delhi")
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    upd = client.put(
        "/api/profile",
        headers=headers,
        json={
            "full_name": "Dana Nair",
            "delivery_address": "42 Indiranagar",
            "city": "Bengaluru",
            "diet": "jain",
            "allergens": ["tree nuts", "soy"],
            "default_budget": 850,
        },
    )
    assert upd.status_code == 200
    prof = upd.json()
    assert prof["full_name"] == "Dana Nair"
    assert prof["city"] == "Bengaluru"
    assert prof["diet"] == "jain"
    assert prof["allergens"] == ["soy", "tree_nut"]
    assert prof["default_budget"] == 850

    bad_diet = client.put("/api/profile", headers=headers, json={"diet": "keto"})
    assert bad_diet.status_code == 422


def test_unauthorized_and_expired_jwt_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/profile").status_code == 401
    assert (
        client.get("/api/profile", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": "fake-id",
            "ver": 1,
            "typ": "access",
            "iss": settings.jwt_issuer,
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )
