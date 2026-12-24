"""Unit & API tests for time-of-day and weather-based smart food recommendations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import httpx
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT
from app.db.base import Base
import app.models  # noqa: F401
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from app.services.auth_service import UserContext
from app.services.dataset_importer import import_dataset
from app.services.recommendation_service import get_smart_recommendations
from app.services.weather_service import (
    WeatherSnapshot,
    classify_time_of_day,
    classify_weather,
    clear_weather_cache,
    fetch_weather_sync,
)

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"
_IST = timezone(timedelta(hours=5, minutes=30))


def _make_rec_env(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path / 'recs.db').as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    with sf() as db:
        import_dataset(db, OFFICIAL_DATASET_DIR, source_format="json")

    app = create_app()

    def _override_db():
        with sf() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app), sf, engine


def test_classify_time_of_day_all_four_buckets():
    assert classify_time_of_day(datetime(2026, 12, 23, 8, 30, tzinfo=_IST)).meal_slot == "morning"
    assert classify_time_of_day(datetime(2026, 12, 23, 13, 0, tzinfo=_IST)).meal_slot == "afternoon"
    assert classify_time_of_day(datetime(2026, 12, 23, 18, 15, tzinfo=_IST)).meal_slot == "evening"
    assert classify_time_of_day(datetime(2026, 12, 23, 22, 0, tzinfo=_IST)).meal_slot == "night"
    assert classify_time_of_day(datetime(2026, 12, 23, 1, 30, tzinfo=_IST)).meal_slot == "night"


def test_classify_weather_rainy_hot_cold_and_pleasant():
    assert classify_weather(24.0, 61)[0] == "rainy"
    assert classify_weather(29.0, 0, precipitation_mm=1.2)[0] == "rainy"
    assert classify_weather(35.0, 0)[0] == "hot"
    assert classify_weather(15.0, 1)[0] == "cold"
    assert classify_weather(24.0, 2)[0] == "pleasant"


def test_weather_cache_and_graceful_failure_fallback(monkeypatch):
    clear_weather_cache()
    calls = {"count": 0}

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"current": {"temperature_2m": 23.5, "precipitation": 2.1, "weather_code": 63}}

    def _fake_get(url, params=None, timeout=None):
        calls["count"] += 1
        return _FakeResp()

    monkeypatch.setattr(httpx, "get", _fake_get)
    w1 = fetch_weather_sync(city="Mumbai")
    w2 = fetch_weather_sync(city="Mumbai")
    assert w1.available is True and w1.condition == "rainy" and w1.source == "open_meteo"
    assert w2.available is True and w2.source == "cache"
    assert calls["count"] == 1  # cached!

    # Simulate timeout / outage -> must NOT raise, returns unavailable fallback
    clear_weather_cache()

    def _failing_get(url, params=None, timeout=None):
        raise httpx.TimeoutException("Open-Meteo timeout")

    monkeypatch.setattr(httpx, "get", _failing_get)
    wf = fetch_weather_sync(city="Pune")
    assert wf.available is False
    assert wf.condition == "unavailable"
    assert wf.source == "unavailable"


def test_recommendations_respect_diet_allergen_budget_and_real_catalog(tmp_path):
    _, sf, engine = _make_rec_env(tmp_path)
    try:
        ctx = UserContext(
            user_id="u-rec-1",
            email="jain@example.com",
            full_name="Jain User",
            delivery_address="MG Road",
            city="Bengaluru",
            lat=12.9716,
            lng=77.5946,
            diet="jain",
            allergens=["peanut", "dairy"],
            default_budget=350,
            is_eval=True,
        )
        rainy = WeatherSnapshot(
            city="Bengaluru",
            condition="rainy",
            label="Perfect for rainy weather",
            temp_c=22.0,
            weather_code=61,
            source="open_meteo",
            available=True,
        )
        with sf() as db:
            res = get_smart_recommendations(
                db,
                user_context=ctx,
                limit=8,
                now_override=datetime(2026, 12, 23, 18, 0, tzinfo=_IST),
                weather_override=rainy,
            )
            assert res.city == "Bengaluru"
            assert res.time_context.meal_slot == "evening"
            assert len(res.items) > 0
            for item in res.items:
                dish = db.get(Dish, item.dish_id)
                rest = db.get(Restaurant, item.restaurant_id)
                # Real dataset dish & open restaurant ONLY
                assert dish is not None and rest is not None
                assert rest.is_open is True and rest.city == "Bengaluru"
                assert dish.is_available is True
                # Strict Jain + allergen + total-inclusive budget enforcement
                assert dish.veg_type == "veg" and dish.jain_friendly is True
                assert "peanut" not in (dish.allergens or [])
                assert "dairy" not in (dish.allergens or [])
                assert item.estimated_total <= 350
                assert item.reason
                assert item.tag_label
    finally:
        engine.dispose()


def test_recommendations_api_continues_when_weather_fails(tmp_path, monkeypatch):
    clear_weather_cache()

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("network down")

    monkeypatch.setattr(httpx, "get", _boom)

    client, _, engine = _make_rec_env(tmp_path)
    try:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Mumbai", "budget": 500},
        ).json()["token"]
        resp = client.get(
            "/api/recommendations?limit=5",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["city"] == "Mumbai"
        assert body["weather"]["available"] is False
        assert body["weather"]["condition"] == "unavailable"
        assert body["diet_applied"] == "veg"
        assert len(body["items"]) > 0
        for item in body["items"]:
            assert item["city"] == "Mumbai"
            assert item["veg_type"] == "veg"
            assert "peanut" not in item["allergens"]
            assert item["estimated_total"] <= 500
    finally:
        engine.dispose()
