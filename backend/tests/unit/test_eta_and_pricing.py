"""Unit tests for deterministic ETA and integer-INR pricing calculations."""

from app.services.eta import calculate_eta, haversine_km
from app.services.pricing import calculate_order_pricing


def test_haversine_distance_sanity():
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0
    # Bengaluru to Mumbai is roughly ~840 km
    dist = haversine_km(12.9716, 77.5946, 19.0760, 72.8777)
    assert 820 < dist < 870


def test_eta_is_deterministic_with_coordinates_and_fallbacks():
    e1 = calculate_eta(
        prep_minutes=15,
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        user_lat=12.9716,
        user_lng=77.5946,
    )
    e2 = calculate_eta(
        prep_minutes=15,
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        user_lat=12.9716,
        user_lng=77.5946,
    )
    assert e1 == e2
    assert e1.distance_source == "coordinates"
    assert e1.eta_minutes == e1.prep_minutes + e1.travel_minutes + e1.handover_minutes

    # City center fallback when user lat/lng missing
    fallback = calculate_eta(
        prep_minutes=20,
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        user_city="Bengaluru",
    )
    assert fallback.distance_source == "city_center_fallback"
    assert fallback.eta_minutes == e1.eta_minutes + 5

    # Default fixed distance fallback when restaurant coords missing
    default_fb = calculate_eta(
        prep_minutes=10,
        restaurant_lat=None,
        restaurant_lng=None,
    )
    assert default_fb.distance_source == "default_fallback"
    assert default_fb.distance_km == 4.0
    assert default_fb.eta_minutes == default_fb.prep_minutes + default_fb.travel_minutes + default_fb.handover_minutes


def test_pricing_integer_rules():
    empty = calculate_order_pricing(0)
    assert empty.total == 0 and empty.delivery_fee == 0 and empty.tax == 0

    below = calculate_order_pricing(300)
    assert below.delivery_fee == 40
    assert below.tax == 15  # 5% of 300
    assert below.total == 355

    free = calculate_order_pricing(500)
    assert free.delivery_fee == 0
    assert free.tax == 25  # 5% of 500
    assert free.total == 525
