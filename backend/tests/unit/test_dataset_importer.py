"""Unit tests verifying official dataset import (JSON, CSV, idempotency, malformed rows)."""

import json
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import PROJECT_ROOT
from app.models.catalog import Dish, Restaurant
from app.services.dataset_importer import import_dataset

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"


def test_import_official_json_counts_and_relationships(db_session, tmp_path: Path):
    report_path = tmp_path / "report_json.json"
    report = import_dataset(
        db_session,
        OFFICIAL_DATASET_DIR,
        source_format="json",
        report_path=report_path,
    )

    assert report.source_format == "json"
    assert report.restaurants.total_rows == 120
    assert report.restaurants.valid_rows == 120
    assert report.restaurants.inserted == 120
    assert report.restaurants.rejected == 0
    assert report.dishes.total_rows == 3000
    assert report.dishes.valid_rows == 3000
    assert report.dishes.inserted == 3000
    assert report.dishes.rejected == 0
    assert report.intent_count == 40
    assert report_path.exists()

    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

    # Key IDs preserved as required by AccioJob automated tests
    r001 = db_session.get(Restaurant, "R001")
    d0001 = db_session.get(Dish, "D0001")
    assert r001 is not None and d0001 is not None
    assert d0001.restaurant_id == "R001"
    assert len(r001.dishes) == 25

    # Closed restaurants preserved
    closed_count = db_session.scalar(
        select(func.count(Restaurant.id)).where(Restaurant.is_open.is_(False))
    )
    assert closed_count == 9

    # Re-import is fully idempotent (0 new inserts, all recognized as DB duplicates)
    second = import_dataset(db_session, OFFICIAL_DATASET_DIR, source_format="json")
    assert second.restaurants.inserted == 0
    assert second.restaurants.duplicates_in_db == 120
    assert second.dishes.inserted == 0
    assert second.dishes.duplicates_in_db == 3000


def test_import_official_csv_matches_json(db_session):
    report = import_dataset(db_session, OFFICIAL_DATASET_DIR, source_format="csv")
    assert report.source_format == "csv"
    assert report.restaurants.inserted == 120
    assert report.dishes.inserted == 3000
    assert report.restaurants.rejected == 0
    assert report.dishes.rejected == 0

    # Verify semicolon-separated allergens parsed into normalized lists
    sample_with_allergens = db_session.scalar(
        select(Dish).where(Dish.id == "D0003")
    )
    assert sample_with_allergens is not None
    assert isinstance(sample_with_allergens.allergens, list)


def test_import_handles_malformed_duplicate_and_orphan_records(db_session, tmp_path: Path):
    rests = [
        {
            "id": "R900",
            "name": "Valid Rest",
            "city": "Pune",
            "cuisine": "Indian",
            "description": "Nice",
            "lat": 18.5,
            "lng": 73.8,
            "rating": 4.2,
            "open_hours": "10:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
        # duplicate ID in same file
        {
            "id": "R900",
            "name": "Duplicate Rest",
            "city": "Pune",
            "cuisine": "Indian",
            "description": "Dup",
            "lat": 18.5,
            "lng": 73.8,
            "rating": 4.0,
            "open_hours": "10:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
        # malformed rating (> 5.0)
        {
            "id": "R901",
            "name": "Bad Rating",
            "city": "Pune",
            "cuisine": "Indian",
            "description": "Bad",
            "lat": 18.5,
            "lng": 73.8,
            "rating": 9.9,
            "open_hours": "10:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
    ]
    dishes = [
        {
            "id": "D9001",
            "restaurant_id": "R900",
            "name": "Valid Mild Sweet",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 0,
            "allergens": ["peanuts"],
            "price": 120,
            "prep_minutes": 10,
            "rating": 4.5,
        },
        # orphan restaurant FK
        {
            "id": "D9002",
            "restaurant_id": "R999",
            "name": "Orphan Dish",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 2,
            "allergens": [],
            "price": 100,
            "prep_minutes": 10,
            "rating": 4.0,
        },
        # invalid jain nonveg
        {
            "id": "D9003",
            "restaurant_id": "R900",
            "name": "Impossible Jain Chicken",
            "veg_type": "nonveg",
            "jain_friendly": True,
            "spice_level": 3,
            "allergens": [],
            "price": 250,
            "prep_minutes": 15,
            "rating": 4.0,
        },
    ]
    (tmp_path / "restaurants.json").write_text(json.dumps(rests), encoding="utf-8")
    (tmp_path / "dishes.json").write_text(json.dumps(dishes), encoding="utf-8")

    report = import_dataset(db_session, tmp_path, source_format="json")
    assert report.restaurants.inserted == 1
    assert report.restaurants.duplicates_in_file == 1
    assert report.restaurants.rejected == 1
    assert report.dishes.inserted == 1
    assert report.dishes.rejected == 2

    saved_dish = db_session.get(Dish, "D9001")
    assert saved_dish is not None
    assert saved_dish.allergens == ["peanut"]
    assert saved_dish.spice_level == 0
