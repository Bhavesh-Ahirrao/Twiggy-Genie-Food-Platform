"""Time-of-day classifier and cached Open-Meteo weather fetcher (no API key required)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Dict, Optional, Tuple

import httpx

from app.core.config import get_settings
from app.core.constants import CITY_COORDINATES, default_coords_for_city, normalize_city

logger = logging.getLogger(__name__)

# IST offset fallback avoids requiring OS tzdata package on Windows Python 3.10
_IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather interpretation codes indicating precipitation/rain/drizzle/storm
_RAIN_WMO_CODES = frozenset(
    {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
)
_SNOW_WMO_CODES = frozenset({71, 73, 75, 77, 85, 86})

# In-memory TTL cache keyed by rounded (lat, lng)
_WEATHER_CACHE: Dict[Tuple[float, float], Tuple[float, "WeatherSnapshot"]] = {}


@dataclass(frozen=True)
class TimeContext:
    """IST time-of-day meal slot classification."""

    meal_slot: str  # "morning" | "afternoon" | "evening" | "night"
    label: str  # Human-readable label e.g. "Evening snacks"
    local_time_ist: str  # HH:MM IST
    hour_ist: int


@dataclass(frozen=True)
class WeatherSnapshot:
    """Normalized weather context for one city/coordinate pair."""

    city: str
    condition: str  # "rainy" | "hot" | "cold" | "pleasant" | "unavailable"
    label: str  # e.g. "Perfect for rainy weather"
    temp_c: Optional[float]
    weather_code: Optional[int]
    source: str  # "open_meteo" | "cache" | "unavailable"
    available: bool


def classify_time_of_day(now: Optional[datetime] = None) -> TimeContext:
    """Classify an instant into Morning / Afternoon / Evening / Night in IST."""
    if now is None:
        ist_now = datetime.now(_IST_TZ)
    elif now.tzinfo is None:
        ist_now = now.replace(tzinfo=_IST_TZ)
    else:
        ist_now = now.astimezone(_IST_TZ)

    hour = ist_now.hour
    time_str = ist_now.strftime("%H:%M IST")

    if 5 <= hour < 12:
        return TimeContext(meal_slot="morning", label="Morning breakfast", local_time_ist=time_str, hour_ist=hour)
    if 12 <= hour < 17:
        return TimeContext(meal_slot="afternoon", label="Afternoon lunch", local_time_ist=time_str, hour_ist=hour)
    if 17 <= hour < 21:
        return TimeContext(meal_slot="evening", label="Evening snacks", local_time_ist=time_str, hour_ist=hour)
    return TimeContext(meal_slot="night", label="Night & late-night food", local_time_ist=time_str, hour_ist=hour)


def classify_weather(temp_c: float, weather_code: int, *, precipitation_mm: float = 0.0) -> Tuple[str, str]:
    """Map Open-Meteo temperature + WMO weather code into a normalized recommendation condition."""
    if weather_code in _RAIN_WMO_CODES or precipitation_mm > 0.2:
        return "rainy", "Perfect for rainy weather"
    if weather_code in _SNOW_WMO_CODES or temp_c <= 20.0:
        return "cold", "Warm picks for cool weather"
    if temp_c >= 30.0:
        return "hot", "Cool & light for hot weather"
    return "pleasant", "Great picks for today's weather"


def clear_weather_cache() -> None:
    """Clear in-memory weather cache (used in tests)."""
    _WEATHER_CACHE.clear()


def _resolve_safe_coords(
    city: Optional[str],
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> Tuple[str, Optional[float], Optional[float]]:
    """Resolve and clamp numeric coordinates so outbound URLs never accept untrusted strings."""
    canonical_city = normalize_city(city) or "Bengaluru"
    if lat is not None and lng is not None:
        safe_lat = max(-90.0, min(90.0, float(lat)))
        safe_lng = max(-180.0, min(180.0, float(lng)))
        return canonical_city, round(safe_lat, 2), round(safe_lng, 2)

    default_lat, default_lng = default_coords_for_city(canonical_city)
    if default_lat is None or default_lng is None:
        # Unknown custom city: fall back cleanly without inventing coordinates
        if canonical_city in CITY_COORDINATES:
            default_lat, default_lng = CITY_COORDINATES[canonical_city]
    if default_lat is not None and default_lng is not None:
        return canonical_city, round(default_lat, 2), round(default_lng, 2)
    return canonical_city, None, None


def _unavailable_weather(city: str) -> WeatherSnapshot:
    return WeatherSnapshot(
        city=city,
        condition="unavailable",
        label="Weather unavailable — showing time-based picks",
        temp_c=None,
        weather_code=None,
        source="unavailable",
        available=False,
    )


def fetch_weather_sync(
    *,
    city: Optional[str],
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> WeatherSnapshot:
    """Fetch current weather from Open-Meteo with TTL cache and graceful fallback."""
    settings = get_settings()
    canonical_city, safe_lat, safe_lng = _resolve_safe_coords(city, lat, lng)

    if settings.weather_provider.strip().lower() != "open_meteo":
        return _unavailable_weather(canonical_city)
    if safe_lat is None or safe_lng is None:
        return _unavailable_weather(canonical_city)

    cache_key = (safe_lat, safe_lng)
    now_mono = time.monotonic()
    ttl = max(30, int(settings.weather_cache_ttl_seconds))

    cached = _WEATHER_CACHE.get(cache_key)
    if cached is not None:
        expires_mono, snapshot = cached
        if now_mono < expires_mono:
            return WeatherSnapshot(
                city=canonical_city,
                condition=snapshot.condition,
                label=snapshot.label,
                temp_c=snapshot.temp_c,
                weather_code=snapshot.weather_code,
                source="cache",
                available=snapshot.available,
            )

    params = {
        "latitude": safe_lat,
        "longitude": safe_lng,
        "current": "temperature_2m,precipitation,weather_code",
        "timezone": "Asia/Kolkata",
    }
    try:
        resp = httpx.get(
            OPEN_METEO_URL,
            params=params,
            timeout=max(0.5, float(settings.weather_timeout_seconds)),
        )
        resp.raise_for_status()
        payload = resp.json()
        current = payload.get("current") or {}
        temp_c = float(current["temperature_2m"])
        weather_code = int(current.get("weather_code", 0))
        precipitation = float(current.get("precipitation", 0.0) or 0.0)
        condition, label = classify_weather(temp_c, weather_code, precipitation_mm=precipitation)
        snapshot = WeatherSnapshot(
            city=canonical_city,
            condition=condition,
            label=label,
            temp_c=round(temp_c, 1),
            weather_code=weather_code,
            source="open_meteo",
            available=True,
        )
        _WEATHER_CACHE[cache_key] = (now_mono + ttl, snapshot)
        return snapshot
    except Exception as exc:
        logger.warning("Open-Meteo weather unavailable for %s: %s", canonical_city, type(exc).__name__)
        return _unavailable_weather(canonical_city)
