"""Integration tests for G3 live order tracking SSE endpoint (/api/orders/{id}/stream)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT
from app.db.base import Base
import app.models  # noqa: F401
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from app.services.dataset_importer import import_dataset

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"


def test_order_stream_enforces_auth_ownership_and_emits_sse(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path / 'stream.db').as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    with sf() as db:
        import_dataset(db, OFFICIAL_DATASET_DIR, source_format="json")
        dish = db.scalar(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(True), Dish.is_available.is_(True), Dish.veg_type == "veg")
        )
        assert dish is not None

    app = create_app()

    def _override_db():
        with sf() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    try:
        tok_a = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        tok_b = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        ).json()["token"]
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # Create & place an order for User A, then cancel so SSE finishes immediately
        assert client.post("/api/cart/items", headers=ha, json={"dish_id": dish.id, "quantity": 1}).status_code == 200
        prev = client.post("/api/orders/preview", headers=ha, json={}).json()
        order = client.post(
            "/api/orders",
            headers=ha,
            json={
                "confirmation_token": prev["confirmation_token"],
                "user_confirmed": True,
                "high_value_confirmed": bool(prev["requires_high_value_confirm"]),
            },
        ).json()
        oid = order["id"]
        assert client.post(f"/api/orders/{oid}/cancel", headers=ha, json={"reason": "test"}).status_code == 200

        # Unauthenticated -> 401
        assert client.get(f"/api/orders/{oid}/stream").status_code == 401
        # Cross-user -> 404
        assert client.get(f"/api/orders/{oid}/stream", headers=hb).status_code == 404

        # Owner -> text/event-stream with status + done events
        with client.stream("GET", f"/api/orders/{oid}/stream", headers=ha) as resp:
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers.get("content-type", "")
            body = "".join(resp.iter_text())
        assert "event: status" in body
        assert '"status": "CANCELLED"' in body
        assert "event: done" in body
    finally:
        engine.dispose()
