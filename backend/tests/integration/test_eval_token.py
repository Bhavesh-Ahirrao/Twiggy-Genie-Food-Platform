"""Integration tests for mandatory POST /api/eval/token endpoint."""

import pytest


def test_eval_token_creates_fresh_user_with_exact_preferences(client):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanuts"],
            "city": "Pune",
            "budget": 500,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert list(body.keys()) == ["token"]
    token = body["token"]
    assert isinstance(token, str) and len(token) > 20

    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["is_eval"] is True

    prof = client.get("/api/profile", headers=headers)
    assert prof.status_code == 200
    data = prof.json()
    assert data["diet"] == "veg"
    assert data["allergens"] == ["peanut"]
    assert data["city"] == "Pune"
    assert data["default_budget"] == 500


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_supports_all_four_diets(client, diet):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": "Mumbai", "budget": 400},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    assert prof.json()["diet"] == diet


def test_eval_token_always_creates_fresh_distinct_users(client):
    payload = {"diet": "jain", "allergens": ["gluten"], "city": "Delhi", "budget": 350}
    r1 = client.post("/api/eval/token", json=payload)
    r2 = client.post("/api/eval/token", json=payload)
    assert r1.status_code == 200 and r2.status_code == 200

    t1, t2 = r1.json()["token"], r2.json()["token"]
    assert t1 != t2

    u1 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t1}"}).json()
    u2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"}).json()
    assert u1["id"] != u2["id"]
    assert u1["email"] != u2["email"]


def test_eval_token_rejects_invalid_diet(client):
    resp = client.post(
        "/api/eval/token",
        json={"diet": "carnivore", "allergens": [], "city": "Pune", "budget": 500},
    )
    assert resp.status_code == 422
