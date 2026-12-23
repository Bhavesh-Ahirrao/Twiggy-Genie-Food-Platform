"""End-to-end Phase 2 integration tests backed by the official Twiggy Genie v1 dataset."""

import pytest
from sqlalchemy import select

from app.core.config import PROJECT_ROOT
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Confirmation
from app.services.dataset_importer import import_dataset
from app.services.order_simulator import tick_active_orders

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"


@pytest.fixture()
def seeded_client(client, db_session):
    import_dataset(db_session, OFFICIAL_DATASET_DIR, source_format="json")
    return client, db_session


def _eval_headers(client, diet="nonveg", allergens=None, city="Bengaluru", budget=1000):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _find_dish(db_session, *, restaurant_is_open=True, veg_type="veg", jain_friendly=None, allergen_absent=None, allergen_present=None, restaurant_id=None, min_price=None):
    stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(restaurant_is_open))
    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id)
    if veg_type:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    for dish in db_session.scalars(stmt).all():
        allergens = set(dish.allergens or [])
        if allergen_absent and allergen_absent in allergens:
            continue
        if allergen_present and allergen_present not in allergens:
            continue
        if allergen_absent and allergen_absent in dish.name.lower():
            continue
        return dish
    raise AssertionError("No matching dish found in official dataset")


def test_restaurant_search_filters_pagination_and_sorting(seeded_client):
    client, _db = seeded_client

    # City filter returns only Bengaluru restaurants (20 total)
    resp = client.get("/api/restaurants?city=Bengaluru&page=1&page_size=5&sort_by=rating&sort_order=desc")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 20
    assert len(data["items"]) == 5
    assert data["total_pages"] == 4
    assert all(r["city"] == "Bengaluru" for r in data["items"])
    ratings = [r["rating"] for r in data["items"]]
    assert ratings == sorted(ratings, reverse=True)

    # Open-only + min_rating + jain + max_price + max_eta filters
    filtered = client.get(
        "/api/restaurants?city=Pune&is_open=true&min_rating=3.5&jain=true&max_price=500&max_eta=90&sort_by=eta&sort_order=asc"
    )
    assert filtered.status_code == 200
    fdata = filtered.json()
    assert fdata["total"] >= 1
    assert all(r["city"] == "Pune" and r["is_open"] is True and r["rating"] >= 3.5 and r["has_jain"] is True and r["eta_minutes"] <= 90 for r in fdata["items"])
    etas = [r["eta_minutes"] for r in fdata["items"]]
    assert etas == sorted(etas)

    # Cuisine filter
    cuisine_resp = client.get("/api/restaurants?city=Chennai&cuisine=South%20Indian")
    assert cuisine_resp.status_code == 200
    assert all(r["cuisine"] == "South Indian" and r["city"] == "Chennai" for r in cuisine_resp.json()["items"])

    # Closed filter returns closed restaurants
    closed_resp = client.get("/api/restaurants?is_open=false")
    assert closed_resp.status_code == 200
    assert closed_resp.json()["total"] == 9
    assert all(r["is_open"] is False for r in closed_resp.json()["items"])


def test_menu_retrieval_with_required_fields_and_safety_flags(seeded_client):
    client, _db = seeded_client
    headers = _eval_headers(client, diet="jain", allergens=["peanut"], city="Bengaluru", budget=500)

    resp = client.get("/api/restaurants/R001/menu", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["restaurant"]["id"] == "R001"
    assert body["total_dishes"] == 25
    d0 = body["dishes"][0]
    for key in (
        "id", "name", "description", "price", "cuisine", "ingredients",
        "veg_type", "dietary_classification", "jain_friendly",
        "spice_level", "allergens", "prep_minutes", "rating", "is_available",
        "is_safe_for_user", "safety_reasons",
    ):
        assert key in d0

    # Nonexistent restaurant -> 404
    missing = client.get("/api/restaurants/R999/menu")
    assert missing.status_code == 404


def test_cart_crud_single_restaurant_and_quantity_rules(seeded_client):
    client, db = seeded_client
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru", budget=1000)

    d1 = _find_dish(db, restaurant_id="R001", veg_type="veg")
    d_other = _find_dish(db, restaurant_id="R002", veg_type="veg")

    # Add valid dish
    add1 = client.post("/api/cart/items", headers=headers, json={"dish_id": d1.id, "quantity": 2})
    assert add1.status_code == 200
    cart = add1.json()
    assert cart["restaurant_id"] == "R001"
    assert cart["subtotal"] == d1.price * 2
    assert cart["total"] == cart["subtotal"] + cart["delivery_fee"] + cart["tax"]
    assert cart["eta_minutes"] > 0
    item_id = cart["items"][0]["id"]

    # Negative quantity rejected (422)
    neg = client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": -1})
    assert neg.status_code == 422

    # Different restaurant blocked without replace_cart
    conflict = client.post("/api/cart/items", headers=headers, json={"dish_id": d_other.id, "quantity": 1})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "DIFFERENT_RESTAURANT_IN_CART"

    # Update quantity to 3
    upd = client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 3})
    assert upd.status_code == 200
    assert upd.json()["subtotal"] == d1.price * 3

    # Quantity 0 removes item & clears restaurant
    zero = client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 0})
    assert zero.status_code == 200
    assert zero.json()["items"] == []
    assert zero.json()["restaurant_id"] is None

    # Re-add then switch with replace_cart=true
    client.post("/api/cart/items", headers=headers, json={"dish_id": d1.id, "quantity": 1})
    replaced = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": d_other.id, "quantity": 1, "replace_cart": True},
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant_id"] == "R002"

    # Delete entire cart
    cleared = client.delete("/api/cart", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["items"] == [] and cleared.json()["total"] == 0


def test_diet_allergen_closed_and_unavailable_guards_enforced_in_api(seeded_client):
    client, db = seeded_client

    # Closed restaurant R013 blocked
    nv_headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    closed_dish = _find_dish(db, restaurant_id="R013", restaurant_is_open=False, veg_type="veg")
    res_closed = client.post("/api/cart/items", headers=nv_headers, json={"dish_id": closed_dish.id, "quantity": 1})
    assert res_closed.status_code == 422
    assert res_closed.json()["code"] == "RESTAURANT_CLOSED"

    # Vegetarian blocked from nonveg dish
    veg_headers = _eval_headers(client, diet="veg", city="Bengaluru")
    nonveg_dish = _find_dish(db, restaurant_is_open=True, veg_type="nonveg")
    res_veg = client.post("/api/cart/items", headers=veg_headers, json={"dish_id": nonveg_dish.id, "quantity": 1})
    assert res_veg.status_code == 422
    assert res_veg.json()["code"] == "DIET_VIOLATION"

    # Jain blocked from non-jain veg dish
    jain_headers = _eval_headers(client, diet="jain", city="Bengaluru")
    non_jain_veg = _find_dish(db, restaurant_is_open=True, veg_type="veg", jain_friendly=False)
    res_jain = client.post("/api/cart/items", headers=jain_headers, json={"dish_id": non_jain_veg.id, "quantity": 1})
    assert res_jain.status_code == 422
    assert res_jain.json()["code"] == "DIET_VIOLATION"

    # Peanut allergy blocked (even with plural "peanuts")
    allergy_headers = _eval_headers(client, diet="nonveg", allergens=["peanuts"], city="Bengaluru")
    peanut_dish = _find_dish(db, restaurant_is_open=True, veg_type="veg", allergen_present="peanut")
    res_allergy = client.post("/api/cart/items", headers=allergy_headers, json={"dish_id": peanut_dish.id, "quantity": 1})
    assert res_allergy.status_code == 422
    assert res_allergy.json()["code"] == "ALLERGEN_VIOLATION"

    # Unavailable dish blocked
    safe_dish = _find_dish(db, restaurant_is_open=True, veg_type="veg", jain_friendly=True, allergen_absent="peanut")
    safe_dish.is_available = False
    db.add(safe_dish)
    db.commit()
    res_unavail = client.post("/api/cart/items", headers=jain_headers, json={"dish_id": safe_dish.id, "quantity": 1})
    assert res_unavail.status_code == 422
    assert res_unavail.json()["code"] == "DISH_UNAVAILABLE"


def test_budget_high_value_approval_lifecycle_cancel_and_idempotency(seeded_client):
    client, db = seeded_client
    headers = _eval_headers(client, diet="nonveg", city="Pune", budget=400)

    expensive = _find_dish(db, restaurant_is_open=True, veg_type="veg", min_price=350)
    # Quantity 7 ensures total > ₹2,000
    cart_resp = client.post("/api/cart/items", headers=headers, json={"dish_id": expensive.id, "quantity": 7})
    assert cart_resp.status_code == 200
    assert cart_resp.json()["exceeds_budget"] is True
    assert cart_resp.json()["requires_high_value_confirm"] is True

    # Preview returns token & flags
    preview_resp = client.post("/api/orders/preview", headers=headers, json={})
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["requires_high_value_confirm"] is True
    assert preview["total"] > 2000
    cfm_token = preview["confirmation_token"]

    # Blocked without user_confirmed
    no_confirm = client.post("/api/orders", headers=headers, json={"confirmation_token": cfm_token, "user_confirmed": False})
    assert no_confirm.status_code == 409
    assert no_confirm.json()["code"] == "USER_CONFIRMATION_REQUIRED"

    # Blocked without high_value_confirmed when > ₹2,000
    no_hv = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_token": cfm_token, "user_confirmed": True, "high_value_confirmed": False},
    )
    assert no_hv.status_code == 409
    assert no_hv.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Succeeds when both explicitly approved (with idempotency key)
    place1 = client.post(
        "/api/orders",
        headers={**headers, "X-Idempotency-Key": "order-idem-123"},
        json={"confirmation_token": cfm_token, "user_confirmed": True, "high_value_confirmed": True},
    )
    assert place1.status_code == 201
    order = place1.json()
    assert order["status"] == "PLACED"
    assert order["high_value_confirmed"] is True

    # Duplicate retry returns exact same order (no double order)
    place2 = client.post(
        "/api/orders",
        headers={**headers, "X-Idempotency-Key": "order-idem-123"},
        json={"confirmation_token": cfm_token, "user_confirmed": True, "high_value_confirmed": True},
    )
    assert place2.status_code == 201
    assert place2.json()["id"] == order["id"]

    # Verify backend confirmation state persisted
    cfm_row = db.get(Confirmation, preview["confirmation_id"])
    assert cfm_row is not None and cfm_row.status == "USED" and cfm_row.high_value_confirmed is True

    # Advance through full lifecycle: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    oid = order["id"]
    for expected in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        if expected == "PREPARING":
            # Verify cancel is blocked once PREPARING starts
            step = client.post(f"/api/orders/{oid}/simulate-next", headers=headers)
            assert step.status_code == 200 and step.json()["status"] == "PREPARING"
            cancel_fail = client.post(f"/api/orders/{oid}/cancel", headers=headers, json={"reason": "Too late"})
            assert cancel_fail.status_code == 409
            assert cancel_fail.json()["code"] == "ORDER_NOT_CANCELLABLE"
        else:
            step = client.post(f"/api/orders/{oid}/simulate-next", headers=headers)
            assert step.status_code == 200 and step.json()["status"] == expected

    # Advancing terminal DELIVERED order returns 409
    assert client.post(f"/api/orders/{oid}/simulate-next", headers=headers).status_code == 409

    # Test cancelling a freshly placed order via simulator tick check
    d_small = _find_dish(db, restaurant_is_open=True, veg_type="veg")
    client.post("/api/cart/items", headers=headers, json={"dish_id": d_small.id, "quantity": 1})
    p2 = client.post("/api/orders/preview", headers=headers, json={}).json()
    o2 = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_token": p2["confirmation_token"], "user_confirmed": True},
    ).json()
    assert tick_active_orders(db)  # PLACED -> ACCEPTED
    cancelled = client.post(f"/api/orders/{o2['id']}/cancel", headers=headers, json={"reason": "Changed mind"})
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    # Second cancel rejected
    assert client.post(f"/api/orders/{o2['id']}/cancel", headers=headers, json={}).status_code == 409


def test_cross_user_isolation_on_cart_preview_and_orders(seeded_client):
    client, db = seeded_client
    h1 = _eval_headers(client, diet="nonveg", city="Bengaluru")
    h2 = _eval_headers(client, diet="nonveg", city="Bengaluru")

    dish = _find_dish(db, restaurant_is_open=True, veg_type="veg")
    c1 = client.post("/api/cart/items", headers=h1, json={"dish_id": dish.id, "quantity": 1}).json()
    item_id_u1 = c1["items"][0]["id"]

    # User 2 cannot edit/delete User 1's cart item
    assert client.put(f"/api/cart/items/{item_id_u1}", headers=h2, json={"quantity": 5}).status_code == 404
    assert client.delete(f"/api/cart/items/{item_id_u1}", headers=h2).status_code == 404

    # User 2 cannot use User 1's confirmation token
    p1 = client.post("/api/orders/preview", headers=h1, json={}).json()
    spoof = client.post(
        "/api/orders",
        headers=h2,
        json={"confirmation_token": p1["confirmation_token"], "user_confirmed": True},
    )
    assert spoof.status_code == 409 and spoof.json()["code"] == "INVALID_CONFIRMATION_TOKEN"

    # User 1 places order; User 2 cannot view or cancel it
    o1 = client.post(
        "/api/orders",
        headers=h1,
        json={"confirmation_token": p1["confirmation_token"], "user_confirmed": True},
    ).json()
    assert client.get(f"/api/orders/{o1['id']}", headers=h2).status_code == 404
    assert client.post(f"/api/orders/{o1['id']}/cancel", headers=h2, json={}).status_code == 404
    assert client.get("/api/orders", headers=h2).json() == []
