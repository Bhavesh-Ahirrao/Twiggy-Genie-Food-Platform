"""Comprehensive integration & security tests for collaborative Group Ordering."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT
from app.db.base import Base
import app.models  # noqa: F401
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Confirmation, Order
from app.models.group_order import GroupOrder
from app.services.dataset_importer import import_dataset

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"


def _make_group_test_env(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path / 'group_orders.db').as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    with sf() as db:
        import_dataset(db, OFFICIAL_DATASET_DIR, source_format="json")

    app = create_app()

    def _override_db():
        with sf() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    return client, sf, engine


def _signup_user(client: TestClient, *, email: str, name: str, diet: str = "veg", allergens=None, city="Bengaluru", budget=1000):
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": name,
            "delivery_address": "12 MG Road",
            "city": city,
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": budget,
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, resp.json()["user"]["id"]


def _find_dishes(sf):
    with sf() as db:
        open_rest = db.scalar(
            select(Restaurant).where(Restaurant.is_open.is_(True), Restaurant.city == "Bengaluru")
        )
        closed_rest = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
        other_rest = db.scalar(
            select(Restaurant).where(
                Restaurant.is_open.is_(True),
                Restaurant.id != open_rest.id,
            )
        )
        # Find dishes across open restaurants where we have veg, nonveg, peanut, expensive
        all_open = list(
            db.scalars(select(Restaurant).where(Restaurant.is_open.is_(True))).all()
        )
        chosen = None
        for r in all_open:
            dishes = list(
                db.scalars(
                    select(Dish).where(Dish.restaurant_id == r.id, Dish.is_available.is_(True))
                ).all()
            )
            veg_safe = next((d for d in dishes if d.veg_type == "veg" and "peanut" not in (d.allergens or []) and "peanut" not in d.name.lower()), None)
            nonveg = next((d for d in dishes if d.veg_type == "nonveg"), None)
            peanut = next((d for d in dishes if d.veg_type == "veg" and "peanut" in (d.allergens or [])), None)
            if veg_safe and nonveg and peanut:
                chosen = (r, veg_safe, nonveg, peanut)
                break
        assert chosen is not None
        r, veg_safe, nonveg, peanut = chosen
        other_rest = db.scalar(
            select(Restaurant).where(
                Restaurant.is_open.is_(True),
                Restaurant.id != r.id,
            )
        )
        other_dish = db.scalar(
            select(Dish).where(Dish.restaurant_id == other_rest.id, Dish.is_available.is_(True))
        )
        return r, closed_rest, veg_safe, nonveg, peanut, other_dish


def test_group_order_full_flow_permissions_safety_and_checkout(tmp_path):
    client, sf, engine = _make_group_test_env(tmp_path)
    try:
        rest, closed_rest, veg_safe, nonveg, peanut_veg, other_dish = _find_dishes(sf)

        host_h, _ = _signup_user(client, email="host@example.com", name="Host Aarav", diet="veg", allergens=[], budget=800)
        alice_h, _ = _signup_user(client, email="alice@example.com", name="Alice Jain", diet="veg", allergens=["peanuts"])
        bob_h, _ = _signup_user(client, email="bob@example.com", name="Bob NonVeg", diet="nonveg", allergens=[])
        outsider_h, _ = _signup_user(client, email="outsider@example.com", name="Eve Outsider", diet="veg")

        # 1. Closed restaurant cannot host a group order
        bad_create = client.post(
            "/api/group-orders",
            headers=host_h,
            json={"restaurant_id": closed_rest.id, "title": "Closed Test"},
        )
        assert bad_create.status_code in (400, 409, 422)

        # 2. Host creates group order -> opaque token returned once, only HMAC hash stored in DB
        created = client.post(
            "/api/group-orders",
            headers=host_h,
            json={
                "restaurant_id": rest.id,
                "title": "Friday Team Lunch",
                "split_mode": "BY_ITEM",
                "max_members": 3,
                "expires_in_minutes": 60,
            },
        )
        assert created.status_code == 201, created.text
        c_data = created.json()
        group_id = c_data["group"]["id"]
        invite_token = c_data["invite_token"]
        assert invite_token.startswith("tg_grp_")
        assert c_data["invite_path"] == f"/groups/join/{invite_token}"

        with sf() as db:
            db_grp = db.get(GroupOrder, group_id)
            assert db_grp is not None
            assert db_grp.join_token_hash != invite_token
            assert len(db_grp.join_token_hash) == 64

        # 3. Public invite preview returns NO PII (no email, no address, no member names)
        inv = client.get(f"/api/group-orders/invite/{invite_token}")
        assert inv.status_code == 200
        inv_json = inv.json()
        assert inv_json["is_joinable"] is True
        assert "host@example.com" not in str(inv_json)
        assert "12 MG Road" not in str(inv_json)
        assert "Host Aarav" not in str(inv_json)

        # 4. Alice and Bob join; 4th user blocked by max_members=3
        assert client.post("/api/group-orders/join", headers=alice_h, json={"invite_token": invite_token}).status_code == 200
        assert client.post("/api/group-orders/join", headers=bob_h, json={"invite_token": invite_token}).status_code == 200
        full = client.post("/api/group-orders/join", headers=outsider_h, json={"invite_token": invite_token})
        assert full.status_code == 409
        assert full.json()["code"] == "GROUP_ORDER_FULL"

        # Outsider cannot read group
        assert client.get(f"/api/group-orders/{group_id}", headers=outsider_h).status_code == 404

        # 5. Per-member diet & allergen validation + wrong-restaurant rejection
        assert client.post(
            f"/api/group-orders/{group_id}/items",
            headers=alice_h,
            json={"dish_id": nonveg.id, "quantity": 1},
        ).json()["code"] == "DIET_VIOLATION"

        assert client.post(
            f"/api/group-orders/{group_id}/items",
            headers=alice_h,
            json={"dish_id": peanut_veg.id, "quantity": 1},
        ).json()["code"] == "ALLERGEN_VIOLATION"

        assert client.post(
            f"/api/group-orders/{group_id}/items",
            headers=host_h,
            json={"dish_id": other_dish.id, "quantity": 1},
        ).json()["code"] == "RESTAURANT_DISH_MISMATCH"

        # Valid additions: Host + Alice add veg_safe; Bob adds nonveg
        r_host_add = client.post(
            f"/api/group-orders/{group_id}/items",
            headers=host_h,
            json={"dish_id": veg_safe.id, "quantity": 1},
        )
        assert r_host_add.status_code == 200
        stale_version = r_host_add.json()["version"]

        r_alice_add = client.post(
            f"/api/group-orders/{group_id}/items",
            headers=alice_h,
            json={"dish_id": veg_safe.id, "quantity": 2},
        )
        assert r_alice_add.status_code == 200
        alice_item_id = next(
            i["id"]
            for m in r_alice_add.json()["members"]
            if m["display_name"] == "Alice Jain"
            for i in m["items"]
        )

        # Optimistic concurrency: stale expected_version MUST fail with 409!
        stale_res = client.post(
            f"/api/group-orders/{group_id}/items",
            headers=bob_h,
            json={"dish_id": nonveg.id, "quantity": 1, "expected_version": stale_version},
        )
        assert stale_res.status_code == 409
        assert stale_res.json()["code"] == "GROUP_VERSION_CONFLICT"

        r_bob_add = client.post(
            f"/api/group-orders/{group_id}/items",
            headers=bob_h,
            json={"dish_id": nonveg.id, "quantity": 1, "expected_version": r_alice_add.json()["version"]},
        )
        assert r_bob_add.status_code == 200
        bob_data = r_bob_add.json()

        # Verify shared-table warning surfaced (Bob's nonveg vs Host's veg)
        assert any("differs from host" in w for w in bob_data["safety_warnings"])
        # Verify exact integer split sums equal total
        assert sum(m["total_share"] for m in bob_data["members"]) == bob_data["total"]
        # Friend cannot see host's delivery address
        assert bob_data["delivery_address"] == ""

        # 6. Item ownership & host-only permissions
        assert client.delete(f"/api/group-orders/{group_id}/items/{alice_item_id}", headers=bob_h).status_code == 403
        assert client.post(f"/api/group-orders/{group_id}/lock", headers=bob_h).status_code == 403
        assert client.post(f"/api/group-orders/{group_id}/preview", headers=bob_h).status_code == 403
        assert client.post(f"/api/group-orders/{group_id}/cancel", headers=alice_h).status_code == 403

        # Preview before locking MUST fail
        assert client.post(f"/api/group-orders/{group_id}/preview", headers=host_h).json()["code"] == "GROUP_MUST_BE_LOCKED"

        # 7. Host locks -> members blocked from editing
        locked = client.post(f"/api/group-orders/{group_id}/lock", headers=host_h)
        assert locked.status_code == 200
        assert locked.json()["status"] == "LOCKED"
        assert client.post(
            f"/api/group-orders/{group_id}/items",
            headers=alice_h,
            json={"dish_id": veg_safe.id, "quantity": 1},
        ).json()["code"] == "GROUP_ORDER_LOCKED"

        # Unlock invalidates any pending preview confirmation
        p_first = client.post(f"/api/group-orders/{group_id}/preview", headers=host_h)
        assert p_first.status_code == 200
        stale_cfm = p_first.json()["confirmation_token"]

        assert client.post(f"/api/group-orders/{group_id}/unlock", headers=host_h).status_code == 200
        assert client.post(f"/api/group-orders/{group_id}/lock", headers=host_h).status_code == 200

        stale_checkout = client.post(
            f"/api/group-orders/{group_id}/place-order",
            headers=host_h,
            json={"confirmation_token": stale_cfm, "user_confirmed": True, "high_value_confirmed": False},
        )
        assert stale_checkout.status_code in (400, 403, 409)

        # 8. Fresh preview -> place order -> duplicate checkout blocked
        p_final = client.post(f"/api/group-orders/{group_id}/preview", headers=host_h)
        assert p_final.status_code == 200
        pv = p_final.json()

        # Without user_confirmed=true must fail
        no_confirm = client.post(
            f"/api/group-orders/{group_id}/place-order",
            headers=host_h,
            json={"confirmation_token": pv["confirmation_token"], "user_confirmed": False},
        )
        assert no_confirm.status_code in (400, 403, 409)

        hv_flag = bool(pv["requires_high_value_confirm"])
        if hv_flag:
            no_hv = client.post(
                f"/api/group-orders/{group_id}/place-order",
                headers=host_h,
                json={"confirmation_token": pv["confirmation_token"], "user_confirmed": True, "high_value_confirmed": False},
            )
            assert no_hv.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        placed = client.post(
            f"/api/group-orders/{group_id}/place-order",
            headers=host_h,
            json={
                "confirmation_token": pv["confirmation_token"],
                "user_confirmed": True,
                "high_value_confirmed": hv_flag,
            },
        )
        assert placed.status_code == 201, placed.text
        order_data = placed.json()
        assert order_data["status"] == "PLACED"
        # veg_safe aggregated: Host (1) + Alice (2) = 3!
        agg_veg = next(i for i in order_data["items"] if i["dish_id"] == veg_safe.id)
        assert agg_veg["quantity"] == 3

        # Replay / duplicate checkout MUST fail
        replay = client.post(
            f"/api/group-orders/{group_id}/place-order",
            headers=host_h,
            json={
                "confirmation_token": pv["confirmation_token"],
                "user_confirmed": True,
                "high_value_confirmed": hv_flag,
            },
        )
        assert replay.status_code == 409
        assert replay.json()["code"] == "GROUP_ALREADY_CHECKED_OUT"

        # Existing REST Order endpoint & simulator work seamlessly
        tracked = client.get(f"/api/orders/{order_data['id']}", headers=host_h)
        assert tracked.status_code == 200
        assert tracked.json()["total"] == pv["total"]
        sim = client.post(f"/api/orders/{order_data['id']}/simulate-next", headers=host_h)
        assert sim.status_code == 200 and sim.json()["status"] == "ACCEPTED"
    finally:
        engine.dispose()


def test_group_order_expired_invite_high_value_and_concurrent_checkout(tmp_path):
    client, sf, engine = _make_group_test_env(tmp_path)
    try:
        rest, _, veg_safe, _, _, _ = _find_dishes(sf)
        host_h, _ = _signup_user(client, email="hvhost@example.com", name="HV Host", diet="veg", budget=500)
        friend_h, _ = _signup_user(client, email="friend@example.com", name="Friend", diet="veg")

        # Expired invite link test
        exp_c = client.post(
            "/api/group-orders",
            headers=host_h,
            json={"restaurant_id": rest.id, "title": "Expired", "expires_in_minutes": 15},
        ).json()
        with sf() as db:
            g = db.get(GroupOrder, exp_c["group"]["id"])
            g.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.add(g)
            db.commit()

        assert client.get(f"/api/group-orders/invite/{exp_c['invite_token']}").json()["is_expired"] is True
        exp_join = client.post("/api/group-orders/join", headers=friend_h, json={"invite_token": exp_c["invite_token"]})
        assert exp_join.status_code == 409
        assert exp_join.json()["code"] == "GROUP_INVITE_EXPIRED"

        # High-value (> ₹2,000) + EQUAL split + concurrent checkout race test
        hv_c = client.post(
            "/api/group-orders",
            headers=host_h,
            json={"restaurant_id": rest.id, "title": "Big Party", "split_mode": "EQUAL"},
        ).json()
        gid = hv_c["group"]["id"]
        client.post("/api/group-orders/join", headers=friend_h, json={"invite_token": hv_c["invite_token"]})
        qty_needed = max(2, (2200 // veg_safe.price) + 1)
        added = client.post(
            f"/api/group-orders/{gid}/items",
            headers=host_h,
            json={"dish_id": veg_safe.id, "quantity": qty_needed},
        )
        assert added.status_code == 200
        data = added.json()
        assert data["total"] > 2000
        assert sum(m["total_share"] for m in data["members"]) == data["total"]

        client.post(f"/api/group-orders/{gid}/lock", headers=host_h)
        pv = client.post(f"/api/group-orders/{gid}/preview", headers=host_h).json()
        assert pv["requires_high_value_confirm"] is True

        # Reject without high_value_confirmed
        blocked_hv = client.post(
            f"/api/group-orders/{gid}/place-order",
            headers=host_h,
            json={"confirmation_token": pv["confirmation_token"], "user_confirmed": True, "high_value_confirmed": False},
        )
        assert blocked_hv.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # Concurrent checkout attempts with the same confirmation token: EXACTLY ONE order may be created
        def _try_checkout(_):
            return client.post(
                f"/api/group-orders/{gid}/place-order",
                headers=host_h,
                json={
                    "confirmation_token": pv["confirmation_token"],
                    "user_confirmed": True,
                    "high_value_confirmed": True,
                },
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_try_checkout, [1, 2]))

        assert statuses.count(201) == 1
        assert statuses.count(409) + statuses.count(400) + statuses.count(403) == 1

        with sf() as db:
            assert len(db.scalars(select(Order)).all()) == 1
            used_cfms = list(db.scalars(select(Confirmation).where(Confirmation.status == "USED")).all())
            assert len(used_cfms) == 1
    finally:
        engine.dispose()
