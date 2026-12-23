"""Unit tests for centralized safety service (backend/app/services/safety.py)."""

from types import SimpleNamespace

from app.services.safety import (
    validate_allergens,
    validate_budget,
    validate_dietary_preference,
    validate_dish_availability,
    validate_order_constraints,
    validate_restaurant_status,
)


def _make_rest(**kwargs):
    defaults = {"id": "R001", "name": "Test Kitchen", "is_open": True}
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _make_dish(**kwargs):
    defaults = {
        "id": "D0001",
        "restaurant_id": "R001",
        "name": "Paneer Pulao",
        "veg_type": "veg",
        "jain_friendly": False,
        "allergens": ["dairy"],
        "price": 250,
        "is_available": True,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_dietary_rules():
    veg_dish = _make_dish(veg_type="veg", jain_friendly=False)
    jain_dish = _make_dish(veg_type="veg", jain_friendly=True, name="Jain Dal")
    egg_dish = _make_dish(veg_type="egg", jain_friendly=False, name="Egg Bhurji")
    nonveg_dish = _make_dish(veg_type="nonveg", jain_friendly=False, name="Chicken Curry")

    assert validate_dietary_preference("veg", veg_dish).allowed is True
    assert validate_dietary_preference("veg", egg_dish).allowed is False
    assert validate_dietary_preference("veg", nonveg_dish).allowed is False

    assert validate_dietary_preference("jain", jain_dish).allowed is True
    assert validate_dietary_preference("jain", veg_dish).allowed is False
    assert validate_dietary_preference("jain", egg_dish).allowed is False
    assert validate_dietary_preference("jain", nonveg_dish).allowed is False

    assert validate_dietary_preference("eggetarian", veg_dish).allowed is True
    assert validate_dietary_preference("eggetarian", egg_dish).allowed is True
    assert validate_dietary_preference("eggetarian", nonveg_dish).allowed is False

    assert validate_dietary_preference("nonveg", nonveg_dish).allowed is True


def test_allergen_rules_including_fail_safe_missing_metadata():
    # Direct allergen hit with plural normalization
    peanut_dish = _make_dish(name="Thai Curry", allergens=["peanut"])
    res = validate_allergens(["peanuts"], peanut_dish)
    assert res.allowed is False and res.code == "ALLERGEN_VIOLATION"

    # Missing allergen metadata MUST fail safely
    unknown_dish = _make_dish(name="Mystery Bowl", allergens=None)
    res_missing = validate_allergens(["peanut"], unknown_dish)
    assert res_missing.allowed is False and res_missing.code == "ALLERGEN_DATA_MISSING"

    # Keyword check on dish name / extra ingredients catches undeclared allergen
    prawn_dish = _make_dish(name="Crispy Prawn Fry", veg_type="nonveg", allergens=[])
    assert validate_allergens(["shellfish"], prawn_dish).allowed is False

    ing_dish = _make_dish(name="Special Salad", allergens=[])
    assert validate_allergens(["peanut"], ing_dish, extra_ingredients=["crushed peanut"]).allowed is False

    # Eggless phrase should not false-positive for egg allergen
    eggless_cake = _make_dish(name="Eggless Chocolate Cake", allergens=[])
    assert validate_allergens(["egg"], eggless_cake).allowed is True


def test_budget_and_high_value_rules():
    ok = validate_budget(300, 500)
    assert ok.allowed is True and ok.exceeds_budget is False and ok.requires_high_value_confirm is False

    warn = validate_budget(700, 500)
    assert warn.allowed is True and warn.exceeds_budget is True and len(warn.warnings) == 1

    hv_blocked = validate_budget(2100, 500, high_value_confirmed=False)
    assert hv_blocked.allowed is False
    assert hv_blocked.code == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert hv_blocked.requires_high_value_confirm is True

    hv_ok = validate_budget(2100, 500, high_value_confirmed=True)
    assert hv_ok.allowed is True and hv_ok.requires_high_value_confirm is True


def test_restaurant_status_availability_and_combined_constraints():
    closed = _make_rest(is_open=False)
    open_r = _make_rest(is_open=True)
    unavail = _make_dish(is_available=False)
    safe = _make_dish(veg_type="veg", jain_friendly=True, allergens=[])

    assert validate_restaurant_status(closed).allowed is False
    assert validate_dish_availability(unavail).allowed is False

    assert validate_order_constraints(
        restaurant=open_r,
        dishes_and_quantities=[],
        user_diet="veg",
        user_allergens=[],
        total_amount=0,
        default_budget=500,
    ).code == "EMPTY_CART"

    assert validate_order_constraints(
        restaurant=closed,
        dishes_and_quantities=[(safe, 1)],
        user_diet="jain",
        user_allergens=[],
        total_amount=250,
        default_budget=500,
    ).code == "RESTAURANT_CLOSED"

    other_rest_dish = _make_dish(restaurant_id="R002", veg_type="veg", allergens=[])
    assert validate_order_constraints(
        restaurant=open_r,
        dishes_and_quantities=[(other_rest_dish, 1)],
        user_diet="veg",
        user_allergens=[],
        total_amount=250,
        default_budget=500,
    ).code == "MIXED_RESTAURANT_CART"
