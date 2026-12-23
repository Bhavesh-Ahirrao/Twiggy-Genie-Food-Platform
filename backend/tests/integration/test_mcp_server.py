"""End-to-end integration tests for the real Streamable HTTP MCP server at /mcp.

Uses the official `mcp.client.streamable_http.streamablehttp_client` + `ClientSession`
against a live Uvicorn HTTP server bound to an ephemeral localhost port.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import threading
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
import uvicorn

from app.core.config import PROJECT_ROOT
from app.core.security import hash_opaque_token
from app.db.base import Base
import app.models  # noqa: F401
from app.db.session import build_engine
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Confirmation
from app.services.dataset_importer import import_dataset

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_mcp_server(tmp_path_factory):
    """Launch a real Uvicorn server backed by an isolated SQLite DB seeded with the official dataset."""
    tmp_dir: Path = tmp_path_factory.mktemp("mcp_live")
    db_file = tmp_dir / "mcp_live.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = build_engine(db_url)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    with session_factory() as db:
        import_dataset(db, OFFICIAL_DATASET_DIR, source_format="json")

    app = create_app()
    from app.db.session import get_db

    def _override_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    app.state.mcp_session_factory = session_factory

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    # Wait for server readiness
    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            pass
        time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("Live MCP test server failed to start")

    try:
        yield {
            "base_url": base_url,
            "mcp_url": f"{base_url}/mcp",
            "session_factory": session_factory,
        }
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        engine.dispose()


def _create_eval_token(base_url: str, *, diet="veg", allergens=None, city="Bengaluru", budget=500) -> str:
    resp = httpx.post(
        f"{base_url}/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        timeout=5.0,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _parse_tool_json(result) -> dict:
    assert not result.isError, f"Expected tool success, got error: {result.content}"
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    text_blocks = [b.text for b in result.content if hasattr(b, "text")]
    assert text_blocks, "Tool returned no text or structured content"
    return json.loads(text_blocks[0])


def _find_dish(session_factory, *, is_open=True, veg_type="veg", jain_friendly=None, allergen_present=None, allergen_absent=None, restaurant_id=None, min_price=None) -> Dish:
    with session_factory() as db:
        stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(is_open))
        if restaurant_id:
            stmt = stmt.where(Dish.restaurant_id == restaurant_id)
        if veg_type:
            stmt = stmt.where(Dish.veg_type == veg_type)
        if jain_friendly is not None:
            stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
        if min_price is not None:
            stmt = stmt.where(Dish.price >= min_price)
        for dish in db.scalars(stmt).all():
            allergens = set(dish.allergens or [])
            if allergen_present and allergen_present not in allergens:
                continue
            if allergen_absent and (allergen_absent in allergens or allergen_absent in dish.name.lower()):
                continue
            return dish
    raise AssertionError("No matching dish found")


@asynccontextmanager
async def _mcp_session(mcp_url: str, token: str):
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=30.0,
    ) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


def test_mcp_auth_rejects_missing_and_invalid_bearer_tokens_without_redirect(live_mcp_server):
    mcp_url = live_mcp_server["mcp_url"]
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }

    # Verify exact /mcp responds directly (NO 307 redirect!)
    r_missing = httpx.post(mcp_url, json=init_body, follow_redirects=False, timeout=5.0)
    assert r_missing.status_code == 401
    assert "bearer" in r_missing.headers.get("www-authenticate", "").lower()

    r_invalid = httpx.post(
        mcp_url,
        json=init_body,
        headers={"Authorization": "Bearer totally-invalid-token"},
        follow_redirects=False,
        timeout=5.0,
    )
    assert r_invalid.status_code == 401


@pytest.mark.asyncio
async def test_mcp_discovery_and_all_eight_tools_end_to_end(live_mcp_server):
    base_url = live_mcp_server["base_url"]
    mcp_url = live_mcp_server["mcp_url"]
    sf = live_mcp_server["session_factory"]

    token = _create_eval_token(base_url, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=800)
    safe_dish = _find_dish(sf, is_open=True, veg_type="veg", allergen_absent="peanut")

    async with _mcp_session(mcp_url, token) as session:
        # 1. Exact 8 tool discovery & no user_id parameter on any tool
        tools_resp = await session.list_tools()
        tool_names = {t.name for t in tools_resp.tools}
        assert tool_names == EXPECTED_TOOLS
        for tool in tools_resp.tools:
            props = (tool.inputSchema or {}).get("properties", {})
            assert "user_id" not in props, f"Tool {tool.name} must not accept user_id"

        # 2. search_restaurants
        sr = _parse_tool_json(
            await session.call_tool("search_restaurants", {"city": "Bengaluru", "is_open": True, "dietary_preference": "veg"})
        )
        assert sr["total"] > 0
        assert all(r["city"] == "Bengaluru" and r["is_open"] is True for r in sr["restaurants"])

        # 3. get_menu (official test ID R001)
        menu = _parse_tool_json(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
        assert menu["restaurant"]["id"] == "R001"
        assert menu["total_dishes"] == 25

        # 4. add_to_cart
        added = _parse_tool_json(
            await session.call_tool("add_to_cart", {"dish_id": safe_dish.id, "quantity": 1})
        )
        assert added["validation"]["allowed"] is True
        assert added["cart"]["subtotal"] == safe_dish.price

        # 5. view_cart
        cart = _parse_tool_json(await session.call_tool("view_cart", {}))
        assert len(cart["items"]) == 1
        assert cart["items"][0]["dish_id"] == safe_dish.id
        assert cart["total"] == cart["subtotal"] + cart["delivery_fee"] + cart["tax"]

        # 6. preview_order
        preview = _parse_tool_json(await session.call_tool("preview_order", {}))
        confirmation_id = preview["confirmation_id"]
        assert confirmation_id.startswith("tg_cfm_")
        assert preview["total"] == cart["total"]

        # 7. place_order
        order = _parse_tool_json(
            await session.call_tool("place_order", {"confirmation_id": confirmation_id})
        )
        order_id = order["order_id"]
        assert order["status"] == "PLACED"
        assert order["total"] == preview["total"]

        # Replay of used confirmation MUST fail
        replay = await session.call_tool("place_order", {"confirmation_id": confirmation_id})
        assert replay.isError is True

        # 8. track_order
        tracked = _parse_tool_json(await session.call_tool("track_order", {"order_id": order_id}))
        assert tracked["order_id"] == order_id
        assert tracked["status"] == "PLACED"
        assert tracked["status_history"][0]["status"] == "PLACED"

        # 9. cancel_order
        cancelled = _parse_tool_json(
            await session.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP test cancel"})
        )
        assert cancelled["cancelled"] is True
        assert cancelled["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_mcp_guardrails_confirmations_and_user_isolation(live_mcp_server):
    base_url = live_mcp_server["base_url"]
    mcp_url = live_mcp_server["mcp_url"]
    sf = live_mcp_server["session_factory"]

    tok_a = _create_eval_token(base_url, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
    tok_b = _create_eval_token(base_url, diet="nonveg", allergens=[], city="Pune", budget=500)

    peanut_dish = _find_dish(sf, is_open=True, veg_type="veg", allergen_present="peanut")
    nonveg_dish = _find_dish(sf, is_open=True, veg_type="nonveg")
    closed_dish = _find_dish(sf, is_open=False, restaurant_id="R013", veg_type="veg")
    safe_dish = _find_dish(sf, is_open=True, veg_type="veg", allergen_absent="peanut")
    expensive_dish = _find_dish(sf, is_open=True, veg_type="veg", allergen_absent="peanut", min_price=350)

    async with _mcp_session(mcp_url, tok_a) as sess_a:
        # Invalid dish
        res = await sess_a.call_tool("add_to_cart", {"dish_id": "D9999", "quantity": 1})
        assert res.isError is True

        # Allergen violation
        res = await sess_a.call_tool("add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1})
        assert res.isError is True and "ALLERGEN" in str(res.content)

        # Dietary violation
        res = await sess_a.call_tool("add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1})
        assert res.isError is True and "DIET" in str(res.content)

        # Closed restaurant
        res = await sess_a.call_tool("add_to_cart", {"dish_id": closed_dish.id, "quantity": 1})
        assert res.isError is True and "CLOSED" in str(res.content)

        # Invalid confirmation ID
        res = await sess_a.call_tool("place_order", {"confirmation_id": "tg_cfm_fake"})
        assert res.isError is True

        # Modified cart after preview MUST fail
        _parse_tool_json(await sess_a.call_tool("add_to_cart", {"dish_id": safe_dish.id, "quantity": 1}))
        preview1 = _parse_tool_json(await sess_a.call_tool("preview_order", {}))
        cid1 = preview1["confirmation_id"]
        _parse_tool_json(await sess_a.call_tool("add_to_cart", {"dish_id": safe_dish.id, "quantity": 1}))
        drift_res = await sess_a.call_tool("place_order", {"confirmation_id": cid1})
        assert drift_res.isError is True and "CART_CHANGED" in str(drift_res.content)

        # Expired confirmation MUST fail
        preview2 = _parse_tool_json(await sess_a.call_tool("preview_order", {}))
        cid2 = preview2["confirmation_id"]
        with sf() as db:
            cfm = db.scalar(select(Confirmation).where(Confirmation.token_hash == hash_opaque_token(cid2)))
            assert cfm is not None
            cfm.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        exp_res = await sess_a.call_tool("place_order", {"confirmation_id": cid2})
        assert exp_res.isError is True and "EXPIRED" in str(exp_res.content)

        # High-value (> ₹2,000) confirmation workflow
        _parse_tool_json(
            await sess_a.call_tool("add_to_cart", {"dish_id": expensive_dish.id, "quantity": 7, "replace_cart": True})
        )
        hv_preview = _parse_tool_json(await sess_a.call_tool("preview_order", {}))
        assert hv_preview["requires_high_value_confirm"] is True
        hv_cid = hv_preview["confirmation_id"]

        hv_blocked = await sess_a.call_tool("place_order", {"confirmation_id": hv_cid})
        assert hv_blocked.isError is True and "HIGH_VALUE" in str(hv_blocked.content)

        # User B isolation checks (cannot view A's cart or consume A's confirmation_id)
        async with _mcp_session(mcp_url, tok_b) as sess_b:
            b_cart = _parse_tool_json(await sess_b.call_tool("view_cart", {}))
            assert b_cart["items"] == []
            steal = await sess_b.call_tool(
                "place_order", {"confirmation_id": hv_cid, "high_value_confirmed": True}
            )
            assert steal.isError is True

        # User A succeeds with explicit high_value_confirmed=True
        hv_order = _parse_tool_json(
            await sess_a.call_tool("place_order", {"confirmation_id": hv_cid, "high_value_confirmed": True})
        )
        assert hv_order["high_value_confirmed"] is True

        # User B cannot track or cancel User A's order
        async with _mcp_session(mcp_url, tok_b) as sess_b:
            assert (await sess_b.call_tool("track_order", {"order_id": hv_order["order_id"]})).isError is True
            assert (await sess_b.call_tool("cancel_order", {"order_id": hv_order["order_id"]})).isError is True


@pytest.mark.asyncio
async def test_rest_and_mcp_share_exact_same_cart_and_orders(live_mcp_server):
    """Task 7: Verify REST API and /mcp operate on the exact same cart & order records."""
    base_url = live_mcp_server["base_url"]
    mcp_url = live_mcp_server["mcp_url"]
    sf = live_mcp_server["session_factory"]

    token = _create_eval_token(base_url, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=800)
    headers = {"Authorization": f"Bearer {token}"}
    dish = _find_dish(sf, is_open=True, veg_type="veg", allergen_absent="peanut")

    # Add via REST API (same path used by Next.js frontend)
    r_add = httpx.post(f"{base_url}/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 2}, timeout=5.0)
    assert r_add.status_code == 200
    rest_cart = r_add.json()

    async with _mcp_session(mcp_url, token) as session:
        # MCP view_cart MUST see the exact same cart item, quantity, and total
        mcp_cart = _parse_tool_json(await session.call_tool("view_cart", {}))
        assert mcp_cart["cart_id"] == rest_cart["cart_id"]
        assert mcp_cart["total"] == rest_cart["total"]
        assert mcp_cart["items"][0]["dish_id"] == dish.id
        assert mcp_cart["items"][0]["quantity"] == 2

        # Preview & place via MCP
        prev = _parse_tool_json(await session.call_tool("preview_order", {}))
        order = _parse_tool_json(await session.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]}))
        oid = order["order_id"]

    # REST GET /api/cart MUST now be empty; REST GET /api/orders/{oid} MUST see exact order
    assert httpx.get(f"{base_url}/api/cart", headers=headers, timeout=5.0).json()["items"] == []
    r_order = httpx.get(f"{base_url}/api/orders/{oid}", headers=headers, timeout=5.0)
    assert r_order.status_code == 200
    assert r_order.json()["id"] == oid and r_order.json()["total"] == order["total"]

    # Cancel via REST; MCP track_order MUST immediately report CANCELLED
    r_cancel = httpx.post(f"{base_url}/api/orders/{oid}/cancel", headers=headers, json={"reason": "REST cancel"}, timeout=5.0)
    assert r_cancel.status_code == 200 and r_cancel.json()["status"] == "CANCELLED"
    async with _mcp_session(mcp_url, token) as session:
        tracked = _parse_tool_json(await session.call_tool("track_order", {"order_id": oid}))
        assert tracked["status"] == "CANCELLED"
