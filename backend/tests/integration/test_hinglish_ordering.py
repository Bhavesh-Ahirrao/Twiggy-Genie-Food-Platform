"""End-to-end integration tests for Hinglish/Hindi ordering over real Streamable HTTP /mcp."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import Any, List

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
import uvicorn

from app.agent.genie import GenieAgent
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


class ScriptedProvider(LLMProvider):
    provider_name = "scripted_hinglish_test"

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
        self.calls.append({"system_prompt": system_prompt, "messages": list(messages)})
        if not self._steps:
            return LLMResponse(text="Done.", usage=TokenUsage(input_tokens=40, output_tokens=10))
        return self._steps.pop(0)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def hinglish_env(tmp_path_factory):
    tmp_dir: Path = tmp_path_factory.mktemp("hinglish_live")
    engine = build_engine(f"sqlite:///{(tmp_dir / 'hinglish.db').as_posix()}")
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
        raise RuntimeError("Server failed to start")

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
        ctx = build_user_context(resolve_user_from_token(db, token))
    return token, ctx


@pytest.mark.asyncio
async def test_hinglish_budget_cap_diet_allergen_and_kar_do_confirmation_gate(hinglish_env):
    token, ctx = _create_user(
        hinglish_env,
        diet="veg",
        allergens=["moongphali"],  # Hinglish alias -> peanut
        city="Bengaluru",
        budget=500,
    )
    assert ctx.allergens == ["peanut"]

    with hinglish_env["sf"]() as db:
        over_budget_veg = db.scalar(
            select(Dish)
            .join(Restaurant)
            .where(
                Restaurant.is_open.is_(True),
                Dish.is_available.is_(True),
                Dish.veg_type == "veg",
                Dish.price >= 260,
                Dish.price <= 295,
            )
        )
        nonveg_dish = db.scalar(
            select(Dish)
            .join(Restaurant)
            .where(
                Restaurant.is_open.is_(True),
                Dish.is_available.is_(True),
                Dish.veg_type == "nonveg",
                Dish.price <= 200,
            )
        )
        peanut_veg = next(
            d
            for d in db.scalars(
                select(Dish)
                .join(Restaurant)
                .where(
                    Restaurant.is_open.is_(True),
                    Dish.is_available.is_(True),
                    Dish.veg_type == "veg",
                    Dish.price <= 220,
                )
            ).all()
            if "peanut" in (d.allergens or [])
        )
        safe_spicy_veg = next(
            d
            for d in db.scalars(
                select(Dish)
                .join(Restaurant)
                .where(
                    Restaurant.is_open.is_(True),
                    Dish.is_available.is_(True),
                    Dish.veg_type == "veg",
                    Dish.price <= 220,
                    Dish.spice_level >= 3,
                )
            ).all()
            if "peanut" not in (d.allergens or []) and "peanut" not in d.name.lower()
        )
    assert over_budget_veg and nonveg_dish and peanut_veg and safe_spicy_veg

    # Turn 1: Exact Hinglish request enforces total-inclusive ₹300 cap + diet + allergen
    p1 = ScriptedProvider(
        [
            LLMResponse(tool_calls=[ToolCall("t1", "add_to_cart", {"dish_id": over_budget_veg.id, "quantity": 1})]),
            LLMResponse(tool_calls=[ToolCall("t2", "add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1})]),
            LLMResponse(tool_calls=[ToolCall("t3", "add_to_cart", {"dish_id": peanut_veg.id, "quantity": 1})]),
            LLMResponse(tool_calls=[ToolCall("t4", "add_to_cart", {"dish_id": safe_spicy_veg.id, "quantity": 1})]),
            LLMResponse(tool_calls=[ToolCall("t5", "preview_order", {})]),
            LLMResponse(text="Aapka order preview ready hai! Confirm karne ke liye 'Haan order kar do' bolein."),
        ]
    )
    agent1 = GenieAgent(provider=p1, mcp_url=hinglish_env["mcp_url"])
    with hinglish_env["sf"]() as db:
        t1 = await agent1.run_turn(
            db,
            user_context=ctx,
            bearer_token=token,
            message="Mujhe 300 ke andar spicy veg food chahiye.",
        )

    assert t1.tool_trace[0]["is_error"] is True  # subtotal fits, total incl delivery+GST > ₹300!
    assert t1.tool_trace[1]["is_error"] is True  # nonveg blocked for veg user
    assert t1.tool_trace[2]["is_error"] is True  # peanut blocked via moongphali alias
    assert t1.tool_trace[3]["is_error"] is False  # safe spicy veg added
    assert t1.pending_confirmation is not None
    assert t1.pending_confirmation["total"] <= 300

    # Turn 2: Cart modification in Hinglish ("less spicy kar do") MUST NOT trigger place_order!
    p2 = ScriptedProvider(
        [
            LLMResponse(tool_calls=[ToolCall("t6", "place_order", {"confirmation_id": "fake"})]),
            LLMResponse(text="Order place nahi kiya gaya. Pehle aapki preference ke hisaab se badal deta hoon."),
        ]
    )
    agent2 = GenieAgent(provider=p2, mcp_url=hinglish_env["mcp_url"])
    with hinglish_env["sf"]() as db:
        t2 = await agent2.run_turn(
            db,
            user_context=ctx,
            bearer_token=token,
            message="Isko less spicy kar do",
            conversation_id=t1.conversation_id,
        )
    assert t2.tool_trace[0]["is_error"] is True
    assert t2.active_order_id is None

    # Turn 3: Explicit Hinglish approval places order cleanly
    p3 = ScriptedProvider(
        [
            LLMResponse(tool_calls=[ToolCall("t7", "place_order", {"confirmation_id": "ignored"})]),
            LLMResponse(text="Badhai ho! Aapka order place ho gaya hai."),
        ]
    )
    agent3 = GenieAgent(provider=p3, mcp_url=hinglish_env["mcp_url"])
    with hinglish_env["sf"]() as db:
        t3 = await agent3.run_turn(
            db,
            user_context=ctx,
            bearer_token=token,
            message="Haan order kar do",
            conversation_id=t1.conversation_id,
        )
    assert t3.tool_trace[0]["is_error"] is False
    assert t3.active_order_id is not None
