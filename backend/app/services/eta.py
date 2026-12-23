"""Deterministic delivery ETA calculator using Haversine distance + prep time."""

from dataclasses import dataclass
import math
from typing import Optional

from app.core.config import get_settings
from app.core.constants import default_coords_for_city

EARTH_RADIUS_KM = 6371.0
URBAN_ROAD_DETOUR_FACTOR = 1.25
DEFAULT_FALLBACK_DISTANCE_KM = 4.0
MIN_TRAVEL_MINUTES = 5
DEFAULT_PREP_MINUTES = 15


@dataclass(frozen=True)
class ETAResult:
    """Breakdown of a deterministic delivery ETA estimate."""

    prep_minutes: int
    travel_minutes: int
    handover_minutes: int
    eta_minutes: int
    distance_km: float
    distance_source: str  # "coordinates" | "city_center_fallback" | "default_fallback"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two lat/lng points in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def calculate_eta(
    *,
    prep_minutes: int,
    restaurant_lat: Optional[float],
    restaurant_lng: Optional[float],
    user_lat: Optional[float] = None,
    user_lng: Optional[float] = None,
    user_city: Optional[str] = None,
    restaurant_city: Optional[str] = None,
    speed_kmph: Optional[float] = None,
    handover_minutes: Optional[int] = None,
) -> ETAResult:
    """Compute Delivery ETA = prep_minutes + travel_minutes (+ fixed handover).

    Distance resolution priority:
    1. Exact user coordinates + restaurant coordinates -> "coordinates"
    2. City center coordinates for user_city (or restaurant_city) -> "city_center_fallback"
    3. Fixed 4.0 km urban default -> "default_fallback"
    """
    settings = get_settings()
    effective_speed = speed_kmph if speed_kmph and speed_kmph > 0 else settings.default_delivery_speed_kmph
    effective_handover = (
        handover_minutes
        if handover_minutes is not None and handover_minutes >= 0
        else settings.default_fixed_handover_mins
    )
    safe_prep = max(1, int(prep_minutes))

    distance_km = DEFAULT_FALLBACK_DISTANCE_KM
    distance_source = "default_fallback"

    if restaurant_lat is not None and restaurant_lng is not None:
        if user_lat is not None and user_lng is not None:
            distance_km = haversine_km(user_lat, user_lng, restaurant_lat, restaurant_lng)
            distance_source = "coordinates"
        else:
            fallback_lat, fallback_lng = default_coords_for_city(user_city or restaurant_city)
            if fallback_lat is not None and fallback_lng is not None:
                distance_km = haversine_km(fallback_lat, fallback_lng, restaurant_lat, restaurant_lng)
                distance_source = "city_center_fallback"

    road_distance_km = distance_km * URBAN_ROAD_DETOUR_FACTOR
    raw_travel = math.ceil((road_distance_km / effective_speed) * 60.0) if road_distance_km > 0 else MIN_TRAVEL_MINUTES
    travel_minutes = max(MIN_TRAVEL_MINUTES, raw_travel)
    eta_minutes = safe_prep + travel_minutes + effective_handover

    return ETAResult(
        prep_minutes=safe_prep,
        travel_minutes=travel_minutes,
        handover_minutes=effective_handover,
        eta_minutes=eta_minutes,
        distance_km=round(distance_km, 2),
        distance_source=distance_source,
    )
