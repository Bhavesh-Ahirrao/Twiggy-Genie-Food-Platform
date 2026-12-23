"""Robust idempotent importer for the official Twiggy Genie v1 dataset (JSON & CSV)."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DISH_VEG_TYPES, normalize_allergens, normalize_city
from app.models.catalog import Dish, Restaurant

logger = logging.getLogger(__name__)


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "y"):
            return True
        if lowered in ("false", "0", "no", "n"):
            return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _parse_allergens(value: Any) -> List[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return normalize_allergens([str(v) for v in value])
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        # CSV uses `;`-separated allergens; also tolerate JSON array or comma-separated
        if raw.startswith("[") and raw.endswith("]"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return normalize_allergens([str(v) for v in parsed])
            except json.JSONDecodeError:
                pass
        sep = ";" if ";" in raw else ","
        return normalize_allergens([part for part in raw.split(sep) if part.strip()])
    raise ValueError(f"Invalid allergens field: {value!r}")


class RestaurantRecord(BaseModel):
    """Strict validation schema matching restaurants.json / restaurants.csv."""

    id: str = Field(..., min_length=1, max_length=16)
    name: str = Field(..., min_length=1, max_length=200)
    city: str = Field(..., min_length=1, max_length=100)
    cuisine: str = Field(..., min_length=1, max_length=100)
    description: str = ""
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    rating: float = Field(..., ge=0.0, le=5.0)
    open_hours: str = ""
    is_open: bool
    price_band: int = Field(..., ge=1, le=4)

    @field_validator("id", "name", "cuisine", "open_hours", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("city", mode="before")
    @classmethod
    def clean_city(cls, value: Any) -> str:
        normalized = normalize_city(str(value) if value is not None else None)
        if not normalized:
            raise ValueError("city is required")
        return normalized

    @field_validator("description", mode="before")
    @classmethod
    def clean_description(cls, value: Any) -> str:
        return "" if value is None else str(value).strip()

    @field_validator("is_open", mode="before")
    @classmethod
    def clean_is_open(cls, value: Any) -> bool:
        return _parse_bool(value)


class DishRecord(BaseModel):
    """Strict validation schema matching dishes.json / dishes.csv."""

    id: str = Field(..., min_length=1, max_length=16)
    restaurant_id: str = Field(..., min_length=1, max_length=16)
    name: str = Field(..., min_length=1, max_length=200)
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(..., ge=0, le=5)
    allergens: List[str] = Field(default_factory=list)
    price: int = Field(..., gt=0)
    prep_minutes: int = Field(..., gt=0)
    rating: float = Field(..., ge=0.0, le=5.0)

    @field_validator("id", "restaurant_id", "name", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("veg_type", mode="before")
    @classmethod
    def clean_veg_type(cls, value: Any) -> str:
        cleaned = str(value).strip().lower().replace("-", "").replace("_", "")
        if cleaned not in DISH_VEG_TYPES:
            raise ValueError(f"veg_type must be one of {DISH_VEG_TYPES}, got {value!r}")
        return cleaned

    @field_validator("jain_friendly", mode="before")
    @classmethod
    def clean_jain(cls, value: Any) -> bool:
        return _parse_bool(value)

    @field_validator("allergens", mode="before")
    @classmethod
    def clean_allergens(cls, value: Any) -> List[str]:
        return _parse_allergens(value)


@dataclass
class EntityImportStats:
    source_file: str = ""
    total_rows: int = 0
    valid_rows: int = 0
    inserted: int = 0
    duplicates_in_file: int = 0
    duplicates_in_db: int = 0
    rejected: int = 0
    rejection_reasons: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ImportReport:
    timestamp: str
    dataset_dir: str
    source_format: str
    restaurants: EntityImportStats
    dishes: EntityImportStats
    intent_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _read_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if not isinstance(payload, list):
            raise ValueError(f"Expected JSON array in {path}, got {type(payload).__name__}")
        return payload
    if suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    raise ValueError(f"Unsupported dataset file format: {path.suffix} (use .json or .csv)")


def _resolve_source_files(dataset_dir: Path, source_format: str) -> Tuple[Path, Path, str]:
    fmt = source_format.lower()
    if fmt == "auto":
        if (dataset_dir / "restaurants.json").exists() and (dataset_dir / "dishes.json").exists():
            fmt = "json"
        elif (dataset_dir / "restaurants.csv").exists() and (dataset_dir / "dishes.csv").exists():
            fmt = "csv"
        else:
            raise FileNotFoundError(f"No restaurants/dishes JSON or CSV files found in {dataset_dir}")
    if fmt not in ("json", "csv"):
        raise ValueError(f"source_format must be 'auto', 'json', or 'csv', got {source_format!r}")
    return dataset_dir / f"restaurants.{fmt}", dataset_dir / f"dishes.{fmt}", fmt


def _record_rejection(stats: EntityImportStats, row_index: int, row_id: Any, reason: str) -> None:
    stats.rejected += 1
    if len(stats.rejection_reasons) < 100:
        stats.rejection_reasons.append(
            {"row_index": row_index, "id": row_id, "reason": reason}
        )


def import_dataset(
    db: Session,
    dataset_dir: Path,
    *,
    source_format: str = "auto",
    report_path: Optional[Path] = None,
) -> ImportReport:
    """Validate and idempotently import restaurants and dishes from JSON or CSV."""
    rest_file, dish_file, resolved_fmt = _resolve_source_files(dataset_dir, source_format)
    rest_rows = _read_rows(rest_file)
    dish_rows = _read_rows(dish_file)

    rest_stats = EntityImportStats(source_file=str(rest_file), total_rows=len(rest_rows))
    dish_stats = EntityImportStats(source_file=str(dish_file), total_rows=len(dish_rows))

    existing_rest_ids = set(db.scalars(select(Restaurant.id)).all())
    seen_rest_ids: set[str] = set()
    valid_rest_ids = set(existing_rest_ids)

    # 1. Restaurants
    new_restaurants: List[Restaurant] = []
    for idx, raw in enumerate(rest_rows):
        if not isinstance(raw, dict):
            _record_rejection(rest_stats, idx, None, "Row is not an object/dict")
            continue
        try:
            rec = RestaurantRecord.model_validate(raw)
        except ValidationError as exc:
            _record_rejection(rest_stats, idx, raw.get("id"), str(exc.errors()[0]["msg"]))
            continue

        rest_stats.valid_rows += 1
        if rec.id in seen_rest_ids:
            rest_stats.duplicates_in_file += 1
            continue
        seen_rest_ids.add(rec.id)
        valid_rest_ids.add(rec.id)

        if rec.id in existing_rest_ids:
            rest_stats.duplicates_in_db += 1
            continue

        new_restaurants.append(
            Restaurant(
                id=rec.id,
                name=rec.name,
                city=rec.city,
                cuisine=rec.cuisine,
                description=rec.description,
                lat=rec.lat,
                lng=rec.lng,
                rating=rec.rating,
                open_hours=rec.open_hours,
                is_open=rec.is_open,
                price_band=rec.price_band,
            )
        )

    if new_restaurants:
        db.add_all(new_restaurants)
        db.flush()
        rest_stats.inserted = len(new_restaurants)

    # 2. Dishes
    existing_dish_ids = set(db.scalars(select(Dish.id)).all())
    seen_dish_ids: set[str] = set()
    new_dishes: List[Dish] = []

    for idx, raw in enumerate(dish_rows):
        if not isinstance(raw, dict):
            _record_rejection(dish_stats, idx, None, "Row is not an object/dict")
            continue
        try:
            rec = DishRecord.model_validate(raw)
        except ValidationError as exc:
            _record_rejection(dish_stats, idx, raw.get("id"), str(exc.errors()[0]["msg"]))
            continue

        if rec.restaurant_id not in valid_rest_ids:
            _record_rejection(
                dish_stats,
                idx,
                rec.id,
                f"Unknown restaurant_id '{rec.restaurant_id}'",
            )
            continue

        if rec.jain_friendly and rec.veg_type != "veg":
            _record_rejection(
                dish_stats,
                idx,
                rec.id,
                f"Inconsistent record: jain_friendly=true with veg_type='{rec.veg_type}'",
            )
            continue

        dish_stats.valid_rows += 1
        if rec.id in seen_dish_ids:
            dish_stats.duplicates_in_file += 1
            continue
        seen_dish_ids.add(rec.id)

        if rec.id in existing_dish_ids:
            dish_stats.duplicates_in_db += 1
            continue

        new_dishes.append(
            Dish(
                id=rec.id,
                restaurant_id=rec.restaurant_id,
                name=rec.name,
                veg_type=rec.veg_type,
                jain_friendly=rec.jain_friendly,
                spice_level=rec.spice_level,
                allergens=rec.allergens,
                price=rec.price,
                prep_minutes=rec.prep_minutes,
                rating=rec.rating,
                is_available=True,
            )
        )

    if new_dishes:
        db.add_all(new_dishes)
        db.flush()
        dish_stats.inserted = len(new_dishes)

    db.commit()

    # Count intents if present (read-only)
    intents_path = dataset_dir / "intents.json"
    intent_count = 0
    if intents_path.exists():
        try:
            with intents_path.open("r", encoding="utf-8") as fh:
                intents = json.load(fh)
            if isinstance(intents, list):
                intent_count = len(intents)
        except Exception:
            logger.warning("Could not parse %s for intent count", intents_path)

    report = ImportReport(
        timestamp=datetime.now(timezone.utc).isoformat(),
        dataset_dir=str(dataset_dir),
        source_format=resolved_fmt,
        restaurants=rest_stats,
        dishes=dish_stats,
        intent_count=intent_count,
    )

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("w", encoding="utf-8") as fh:
            json.dump(report.to_dict(), fh, indent=2)

    return report
