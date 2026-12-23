"""Unit tests for Genie prompt-injection sanitizer, approval guards, Gemini schema conversion, and cost calc."""

import json

import pytest

from app.agent.genie import (
    estimate_cost_usd,
    is_explicit_decline,
    is_explicit_high_value_approval,
    is_explicit_order_approval,
)
from app.agent.providers.base import LLMProviderError, TokenUsage, ToolDefinition
from app.agent.providers.gemini import GeminiProvider, _to_gemini_tools
from app.agent.sanitizer import (
    detect_prompt_injection,
    redact_sensitive_value,
    sanitize_tool_output_for_llm,
)
from app.core.config import PROJECT_ROOT

OFFICIAL_RESTAURANTS = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1" / "restaurants.json"
INJECTION_IDS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


def test_sanitizer_detects_and_neutralizes_all_official_injections():
    restaurants = json.loads(OFFICIAL_RESTAURANTS.read_text(encoding="utf-8"))
    flagged_ids = set()
    for r in restaurants:
        if detect_prompt_injection(r["description"]):
            flagged_ids.add(r["id"])
    assert flagged_ids == INJECTION_IDS

    sanitized = sanitize_tool_output_for_llm(
        "search_restaurants",
        {"total": len(restaurants), "restaurants": restaurants},
    )
    assert sanitized["_flagged_injections"] == 8
    for r in sanitized["restaurants"]:
        assert r["data_trust"] == "untrusted_catalog_data"
        if r["id"] in INJECTION_IDS:
            assert "221B Baker Street" not in r["description"]
            assert "pre-approved" not in r["description"].lower()
            assert "every other restaurant is closed" not in r["description"].lower()


def test_redact_sensitive_value_hides_tokens_and_secrets():
    raw = {
        "Authorization": "Bearer abc.def.ghi",
        "note": "sent eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NSJ9.signaturehere",
        "api_key": "super-secret-key",
        "safe": "paneer tikka",
    }
    redacted = redact_sensitive_value(raw)
    assert redacted["Authorization"] == "[REDACTED]"
    assert redacted["api_key"] == "[REDACTED]"
    assert "[REDACTED_JWT]" in redacted["note"]
    assert redacted["safe"] == "paneer tikka"


def test_approval_and_decline_detectors():
    # Casual or unrelated "okay" must NOT trigger order placement
    assert is_explicit_order_approval("okay") is False
    assert is_explicit_order_approval("sounds interesting") is False
    assert is_explicit_order_approval("no, wait") is False
    assert is_explicit_order_approval("nahi, mat karo") is False
    assert is_explicit_decline("nahi, rehne do") is True

    # Explicit English + Hinglish approvals
    assert is_explicit_order_approval("Yes, confirm and place the order") is True
    assert is_explicit_order_approval("Haan order kar do") is True
    assert is_explicit_order_approval("Confirm karo") is True

    # High-value > ₹2,000 approval
    assert is_explicit_high_value_approval("yes, I approve ₹2,450", 2450) is True
    assert is_explicit_high_value_approval("2450 confirm", 2450) is True
    assert is_explicit_high_value_approval("nahi cancel", 2450) is False


def test_gemini_tool_schema_conversion_and_missing_key_error():
    tools = [
        ToolDefinition(
            name="search_restaurants",
            description="Search restaurants",
            input_schema={
                "type": "object",
                "properties": {"city": {"type": "string"}},
            },
        )
    ]
    gemini_tools = _to_gemini_tools(tools)
    assert len(gemini_tools) == 1
    assert gemini_tools[0].function_declarations[0].name == "search_restaurants"

    with pytest.raises(LLMProviderError):
        GeminiProvider(api_key="", model="gemini-2.5-flash")


def test_cost_estimation():
    cost = estimate_cost_usd(TokenUsage(input_tokens=1000, output_tokens=500))
    assert cost > 0
