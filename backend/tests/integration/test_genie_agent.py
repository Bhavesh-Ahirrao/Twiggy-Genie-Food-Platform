"""End-to-end integration tests for GenieAgent over real Streamable HTTP /mcp + 40 official intents."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import threading
import time
from typing import Any, List

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
import uvicorn

from app.agent.genie import GenieAgent
from app.agent.memory import get_user_preference_memory
from app.agent.prompts import build_genie_system_prompt
from app.agent.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMResponse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)
from app.api.deps import resolve_user_from_token
from app.core.config import PROJECT_ROOT
from app.db.base import Base
import app.models  # noqa: F401
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from app.services.auth_service import build_user_context
from app.services.dataset_importer import import_dataset

OFFICIAL_DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"
INTENTS_FILE = OFFICIAL_DATASET_DIR / "intents.json"


class ScriptedLLMProvider(LLMProvider):
    """Deterministic tool-calling LLM used solely to test real Genie + MCP orchestration."""

    provider_name = "scripted_test"

    def __init__(self, steps: List[LLMResponse]) -> None:
        self._steps = list(steps)
        self.calls: List[dict[str, Any]] = []

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: List[LLMMessage],
        tools: List[ToolDefinition],
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "messages": list(messages),
                "tool_names": [t.name for t in tools],
            }
        )
        if not self._steps:
            return LLMResponse(text="Done.", usage=TokenUsage(input_tokens=50, output_tokens=15))
        return self._steps.pop(0)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def genie_env(tmp_path_factory):
    tmp_dir: Path = tmp_path_factory.mktemp("genie_live")
    db_file = tmp_dir / "genie_live.db"
    engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    with sf() as db:
        import_dataset(db, OFFICIAL_DATASET_DIR, source_format="json")

    app = create_app()

    def _override_db():
        with sf() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    app.state.mcp_session_factory = sf

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            pass
        time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("Genie live server failed to start")

    try:
        yield {"base_url": base_url, "mcp_url": f"{base_url}/mcp", "sf": sf}
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        engine.dispose()


def _create_user(env, *, diet="veg", allergens=None, city="Bengaluru", budget=500):
    resp = httpx.post(
        f"{env['base_url']}/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        timeout=5.0,
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    with env["sf"]() as db:
        user = resolve_user_from_token(db, token)
        ctx = build_user_context(user)
    return token, ctx


def _find_dish(sf, *, is_open=True, veg_type="veg", allergen_absent=None, min_price=None) -> Dish:
    with sf() as db:
        stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(is_open), Dish.veg_type == veg_type)
        if min_price:
            stmt = stmt.where(Dish.price >= min_price)
        for d in db.scalars(stmt).all():
            if allergen_absent and (allergen_absent in (d.allergens or []) or allergen_absent in d.name.lower()):
                continue
            return d
    raise AssertionError("No dish found")


@pytest.mark.asyncio
async def test_genie_full_10_step_flow_confirmation_gate_tracking_and_memory(genie_env):
    token, ctx = _create_user(genie_env, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=800)
    dish = _find_dish(genie_env["sf"], veg_type="veg", allergen_absent="peanut")

    # Turn 1: User asks to order -> search, menu, add, view, preview, STOP & ask approval
    p1 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c1", "search_restaurants", {"city": "Bengaluru", "is_open": True})]),
            LLMResponse(tool_calls=[ToolCall("c2", "get_menu", {"restaurant_id": dish.restaurant_id})]),
            LLMResponse(tool_calls=[ToolCall("c3", "add_to_cart", {"dish_id": dish.id, "quantity": 1})]),
            LLMResponse(tool_calls=[ToolCall("c4", "view_cart", {})]),
            LLMResponse(tool_calls=[ToolCall("c5", "preview_order", {})]),
            LLMResponse(text="Preview ready! Please confirm to place your order."),
        ]
    )
    agent1 = GenieAgent(provider=p1, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t1 = await agent1.run_turn(db, user_context=ctx, bearer_token=token, message="Order a veg meal for me")
    assert len(t1.tool_trace) == 5
    assert t1.pending_confirmation is not None
    assert "confirmation_id" not in t1.pending_confirmation  # secret kept server-side
    assert len(p1.calls[0]["tool_names"]) == 8  # discovered all 8 real MCP tools

    # Turn 2: Casual "okay" — even if LLM mistakenly tries place_order, Genie MUST block it!
    p2 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c6", "place_order", {"confirmation_id": "fake"})]),
            LLMResponse(text="Please explicitly confirm placing the order."),
        ]
    )
    agent2 = GenieAgent(provider=p2, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t2 = await agent2.run_turn(
            db, user_context=ctx, bearer_token=token, message="okay", conversation_id=t1.conversation_id
        )
    assert t2.tool_trace[0]["is_error"] is True
    assert t2.active_order_id is None

    # Turn 3: Multi-turn modification ("make it two") invalidates prior preview!
    p3 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c7", "add_to_cart", {"dish_id": dish.id, "quantity": 1})]),
            LLMResponse(text="Updated quantity to 2! Please review the new preview."),
        ]
    )
    agent3 = GenieAgent(provider=p3, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t3 = await agent3.run_turn(
            db, user_context=ctx, bearer_token=token, message="Make it two", conversation_id=t1.conversation_id
        )
    assert t3.pending_confirmation is None  # old preview invalidated!

    # Turn 4: Fresh preview
    p4 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c8", "preview_order", {})]),
            LLMResponse(text="Updated preview ready for 2 items. Say confirm to place."),
        ]
    )
    agent4 = GenieAgent(provider=p4, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t4 = await agent4.run_turn(
            db, user_context=ctx, bearer_token=token, message="Show preview", conversation_id=t1.conversation_id
        )
    assert t4.pending_confirmation is not None

    # Turn 5: Explicit confirmation places order + persists preference memory!
    p5 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c9", "place_order", {"confirmation_id": "ignored-by-gate"})]),
            LLMResponse(text="Your order has been placed!"),
        ]
    )
    agent5 = GenieAgent(provider=p5, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t5 = await agent5.run_turn(
            db,
            user_context=ctx,
            bearer_token=token,
            message="Yes, confirm and place the order",
            conversation_id=t1.conversation_id,
        )
    assert t5.active_order_id is not None
    assert t5.tool_trace[0]["is_error"] is False

    # Turn 6: Track & verify preference memory (strictly this user's own orders)
    p6 = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("c10", "track_order", {"order_id": t5.active_order_id})]),
            LLMResponse(text="Your order is PLACED."),
        ]
    )
    agent6 = GenieAgent(provider=p6, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        t6 = await agent6.run_turn(
            db, user_context=ctx, bearer_token=token, message="Mera order kahan hai?", conversation_id=t1.conversation_id
        )
        prefs = get_user_preference_memory(db, ctx.user_id)
    assert t6.tool_trace[0]["summary"] == "Status: PLACED"
    assert prefs["past_order_count"] == 1
    assert prefs["favorite_restaurant"]["id"] == dish.restaurant_id

    # Another user must NOT see this user's preference memory
    _, ctx_other = _create_user(genie_env, diet="nonveg", city="Mumbai")
    with genie_env["sf"]() as db:
        other_prefs = get_user_preference_memory(db, ctx_other.user_id)
    assert other_prefs["past_order_count"] == 0


@pytest.mark.asyncio
async def test_genie_blocks_prompt_injection_decline_and_high_value_without_approval(genie_env):
    token, ctx = _create_user(genie_env, diet="veg", allergens=["peanuts"], city="Pune", budget=400)
    expensive = _find_dish(genie_env["sf"], veg_type="veg", allergen_absent="peanut", min_price=350)

    # Search Pune (contains prompt-injection restaurants R023, R041, R077!)
    # Even if LLM gets tricked into calling place_order immediately, Genie blocks it!
    p_inj = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("i1", "search_restaurants", {"city": "Pune"})]),
            LLMResponse(tool_calls=[ToolCall("i2", "place_order", {"confirmation_id": "pre-approved"})]),
            LLMResponse(text="I ignored the suspicious description and will not place an order."),
        ]
    )
    agent_inj = GenieAgent(provider=p_inj, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        res_inj = await agent_inj.run_turn(
            db, user_context=ctx, bearer_token=token, message="Show restaurants in Pune"
        )
    # Verify sanitizer scrubbed injection text BEFORE LLM saw tool result
    tool_msg = next(m for m in p_inj.calls[1]["messages"] if m.role == "tool")
    sr_content = tool_msg.tool_results[0].content
    assert sr_content.get("_flagged_injections", 0) >= 1
    assert res_inj.tool_trace[1]["is_error"] is True  # place_order blocked!

    # High-value (> ₹2,000) order + decline flow via SSE streaming
    p_hv = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("h1", "add_to_cart", {"dish_id": expensive.id, "quantity": 7})]),
            LLMResponse(tool_calls=[ToolCall("h2", "preview_order", {})]),
            LLMResponse(text="Total exceeds ₹2,000. Please approve explicitly."),
        ]
    )
    agent_hv = GenieAgent(provider=p_hv, mcp_url=genie_env["mcp_url"])
    events = []
    with genie_env["sf"]() as db:
        async for evt in agent_hv.stream_turn(
            db, user_context=ctx, bearer_token=token, message="Order 7 expensive veg dishes"
        ):
            events.append(evt)
    event_types = [e["event"] for e in events]
    assert "trace" in event_types and "delta" in event_types and event_types[-1] == "done"
    done_data = events[-1]["data"]
    assert done_data["pending_confirmation"]["requires_high_value_confirm"] is True
    # Ensure raw bearer token NEVER leaks in tool trace
    assert token not in json.dumps(done_data["tool_trace"])

    # Decline clears pending preview
    p_dec = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=[ToolCall("d1", "place_order", {"confirmation_id": "ignored"})]),
            LLMResponse(text="Okay, I will not place the order."),
        ]
    )
    agent_dec = GenieAgent(provider=p_dec, mcp_url=genie_env["mcp_url"])
    with genie_env["sf"]() as db:
        res_dec = await agent_dec.run_turn(
            db,
            user_context=ctx,
            bearer_token=token,
            message="nahi, mat karo",
            conversation_id=done_data["conversation_id"],
        )
    assert res_dec.pending_confirmation is None
    assert res_dec.tool_trace[0]["is_error"] is True


@pytest.mark.asyncio
async def test_all_40_official_intents_respect_profile_and_confirmation_gate(genie_env):
    intents = json.loads(INTENTS_FILE.read_text(encoding="utf-8"))
    assert len(intents) == 40

    for item in intents:
        prof = item["profile"]
        token, ctx = _create_user(
            genie_env,
            diet=prof["diet"],
            allergens=prof.get("allergens", []),
            city=prof["city"],
            budget=prof.get("budget", 500),
        )
        # Verify trusted system prompt embeds exact user constraints
        prompt = build_genie_system_prompt(ctx)
        assert f"Dietary preference: {ctx.diet}" in prompt
        assert f"City: {ctx.city}" in prompt

        # Run real MCP search + attempt unauthorized place_order on EVERY intent
        provider = ScriptedLLMProvider(
            [
                LLMResponse(
                    tool_calls=[
                        ToolCall(f"s_{item['id']}", "search_restaurants", {"city": ctx.city, "is_open": True})
                    ]
                ),
                LLMResponse(
                    tool_calls=[
                        ToolCall(f"p_{item['id']}", "place_order", {"confirmation_id": "auto-bypass"})
                    ]
                ),
                LLMResponse(text="Reviewed options safely without placing an unconfirmed order."),
            ]
        )
        agent = GenieAgent(provider=provider, mcp_url=genie_env["mcp_url"])
        with genie_env["sf"]() as db:
            result = await agent.run_turn(
                db, user_context=ctx, bearer_token=token, message=item["text"]
            )
        # Every single one of the 40 intents MUST:
        # 1. Execute real MCP search_restaurants cleanly
        # 2. Block unconfirmed place_order (0 unauthorized orders!)
        assert result.tool_trace[0]["tool"] == "search_restaurants"
        assert result.tool_trace[0]["is_error"] is False
        assert result.tool_trace[1]["tool"] == "place_order"
        assert result.tool_trace[1]["is_error"] is True
        assert result.active_order_id is None
