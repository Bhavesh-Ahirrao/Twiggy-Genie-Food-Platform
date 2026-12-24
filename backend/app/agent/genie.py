"""Genie AI orchestrator executing real MCP tools via a provider-agnostic LLM loop."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import re
import time
from typing import Any, AsyncIterator, Dict, List, Optional

from sqlalchemy.orm import Session

from app.agent.memory import (
    append_message,
    get_or_create_conversation,
    get_recent_dialogue_history,
    get_user_preference_memory,
    update_conversation_state,
)
from app.agent.prompts import build_genie_system_prompt
from app.agent.providers.base import (
    LLMMessage,
    LLMProvider,
    TokenUsage,
    ToolExecutionResult,
)
from app.agent.providers.factory import get_llm_provider
from app.agent.sanitizer import redact_sensitive_value
from app.agent.tool_client import open_mcp_tool_session
from app.core.config import get_settings
from app.services.auth_service import UserContext
from app.services.weather_service import classify_time_of_day, fetch_weather_sync

logger = logging.getLogger(__name__)

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Strict explicit approval, decline & modification matchers (English + Hinglish + Hindi)
_DECLINE_PATTERN = re.compile(
    r"(?:\b("
    r"no|nope|don'?t|do\s+not|cancel|stop|wait|hold\s+on|never\s*mind|"
    r"nahi|nahin|nah|abhi\s+nahi|nahi\s+chahiye|mat\s+karo?|rehne\s+do|rehne\s+de|band\s+karo?|ruko|ruk"
    r")\b|(?:नहीं|नही|मत\s*करो?|रहने\s*दो|रहने\s*दे|रुको|रुक|बंद\s*करो?|कैंसल|रद्द|अभी\s*नहीं))",
    re.IGNORECASE,
)

# Modification verbs prevent e.g. "2 dosa add kar do" or "haan, change karo" from acting as order approval
_MODIFICATION_INTENT_PATTERN = re.compile(
    r"(?:\b("
    r"add|remove|delete|swap|replace|change|modify|update|instead|edit|"
    r"less\s+spicy|more\s+spicy|make\s+it|switch|"
    r"hatao?|hatado|badlo|badal|jodo|daalo|dalo|kam\s+kar|zyada\s+kar|ek\s+aur|"
    r"dusra|doosra|alag|pehle\s+dikhao|cart\s+dikhao|preview\s+dikhao"
    r")\b|(?:जोड़ो|हटाओ|हटा|बदलो|बदल|डालो|कम\s*कर|ज्यादा\s*कर|ज़्यादा\s*कर|दूसरा|एक\s*और))",
    re.IGNORECASE,
)

_EXPLICIT_APPROVAL_PATTERN = re.compile(
    r"(?:\b("
    r"yes|yep|yeah|confirm(?:ed)?|approve(?:d)?|proceed|go\s+ahead|"
    r"place\s+(?:the\s+|my\s+)?order|order\s+now|buy\s+now|"
    r"haan|ha+n|ji\s+haan|bilkul|pakka|"
    r"order\s+confirm(?:\s+karo?)?|confirm\s+kar(?:o|\s+do|\s+dijiye)?|"
    r"order\s+(?:place\s+)?kar(?:\s*do|\s*dijiye|o)|"
    r"place\s+kar(?:o|\s+do|\s+dijiye)|"
    r"bhej\s+(?:do|dijiye)|chalo\s+order\s+karo?"
    r")\b|(?:हाँ|हां|बिल्कुल|पक्का|जी\s*हाँ|ऑर्डर\s*कर\s*दो|ऑर्डर\s*करो|ऑर्डर\s*कन्फर्म\s*करो?|ऑर्डर\s*प्लेस\s*करो?|कन्फर्म\s*करो?|कन्फर्म\s*कर\s*दो|भेज\s*दो))",
    re.IGNORECASE,
)

_HIGH_VALUE_APPROVAL_PATTERN = re.compile(
    r"(?:\b("
    r"confirm(?:ed)?|approve(?:d)?|yes\s*,?\s*i\s+approve|proceed|place\s+(?:the\s+|my\s+)?order|"
    r"high\s*value|extra|above\s*2000|over\s*2000|₹?\s*[2-9],?\d{3}|"
    r"haan|ha+n|pakka|bilkul|"
    r"confirm\s+kar(?:o|\s+do|\s+dijiye)?|order\s+(?:place\s+)?kar(?:\s*do|\s*dijiye|o)"
    r")\b|(?:हाँ|हां|पक्का|बिल्कुल|कन्फर्म\s*करो?|कन्फर्म\s*कर\s*दो|ऑर्डर\s*कर\s*दो|ऑर्डर\s*प्लेस\s*करो?|मंजूर))",
    re.IGNORECASE,
)

# English prefix: "under 300", "within ₹350", "budget 400", "up to Rs 250"
_EXPLICIT_MAX_TOTAL_PREFIX_PATTERN = re.compile(
    r"\b(?:under|below|within|max(?:imum)?|budget|less\s+than|at\s+most|upto|up\s+to)\s+(?:₹|rs\.?\s*|inr\s*|rupaye\s*|rupees\s*|रुपये\s*|रुपए\s*)?(\d{2,5})(?!\s*(?:min|mins|minute|minutes|मिनट|km|किमी|hr|hrs|hour|hours|घंटे|घंटा))\b",
    re.IGNORECASE,
)
# Hinglish & Hindi postfix: "300 ke andar", "₹350 tak", "400 se kam", "300 rupaye ke neeche", "300 के अंदर"
_EXPLICIT_MAX_TOTAL_POSTFIX_PATTERN = re.compile(
    r"(?:₹|rs\.?\s*|inr\s*)?(\d{2,5})(?!\s*(?:min|mins|minute|minutes|मिनट|km|किमी|hr|hrs|hour|hours|घंटे|घंटा|log|logo|people|plate|plates|piece|pieces|items?))\s*(?:₹|rs\.?|inr|rupaye|rupees|रुपये|रुपए|रु\.?)?\s*(?:ke\s+(?:andar|ander|neeche|niche|under|bhitar|bheetar|max)|se\s+kam|tak|mein\s+hi|के\s+(?:अंदर|नीचे|भीतर)|से\s+कम|तक)\b",
    re.IGNORECASE,
)
# Separate Devanagari budget prefix (e.g. "बजट 300", "अधिकतम 500")
_EXPLICIT_MAX_TOTAL_HINDI_PREFIX_PATTERN = re.compile(
    r"(?:बजट|अधिकतम|मैक्स)\s*(?:₹|rs\.?\s*|रुपये\s*|रुपए\s*)?(\d{2,5})(?!\s*(?:मिनट|किमी|घंटे))",
    re.IGNORECASE,
)


def _normalize_digits(text: str) -> str:
    """Convert Devanagari digits (०-९) to ASCII digits for consistent parsing."""
    return (text or "").translate(_DEVANAGARI_DIGITS)


def extract_explicit_max_total(text: str) -> Optional[int]:
    """Extract an explicit INR total cap in English, Hinglish, or Hindi."""
    normalized = _normalize_digits(text)
    for pattern in (
        _EXPLICIT_MAX_TOTAL_PREFIX_PATTERN,
        _EXPLICIT_MAX_TOTAL_POSTFIX_PATTERN,
        _EXPLICIT_MAX_TOTAL_HINDI_PREFIX_PATTERN,
    ):
        match = pattern.search(normalized)
        if match:
            val = int(match.group(1))
            return val if val >= 50 else None
    return None


def is_explicit_decline(text: str) -> bool:
    return bool(_DECLINE_PATTERN.search(text or ""))


def is_modification_intent(text: str) -> bool:
    return bool(_MODIFICATION_INTENT_PATTERN.search(text or ""))


def is_explicit_order_approval(text: str) -> bool:
    """Return True only when user unambiguously approves ordering (not casual 'okay' or cart edits)."""
    if not text or is_explicit_decline(text) or is_modification_intent(text):
        return False
    return bool(_EXPLICIT_APPROVAL_PATTERN.search(text))


def is_explicit_high_value_approval(text: str, pending_total: Optional[int] = None) -> bool:
    """Verify explicit secondary approval for orders > ₹2,000."""
    if not text or is_explicit_decline(text) or is_modification_intent(text):
        return False
    normalized = _normalize_digits(text).replace(",", "")
    if pending_total and str(pending_total) in normalized:
        return True
    return bool(_HIGH_VALUE_APPROVAL_PATTERN.search(normalized))


def estimate_cost_usd(usage: TokenUsage) -> float:
    """Compute estimated API cost (USD) from token counts and configured pricing."""
    settings = get_settings()
    input_cost = (usage.input_tokens / 1_000_000.0) * settings.llm_input_cost_per_1m_usd
    output_cost = (usage.output_tokens / 1_000_000.0) * settings.llm_output_cost_per_1m_usd
    return round(input_cost + output_cost, 6)


@dataclass
class GenieTurnResult:
    conversation_id: str
    reply: str
    tool_trace: List[Dict[str, Any]] = field(default_factory=list)
    pending_confirmation: Optional[Dict[str, Any]] = None
    active_order_id: Optional[str] = None
    usage: Dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0


def _sanitize_pending_for_response(pending: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Never expose raw confirmation_id token unnecessarily in client metadata."""
    if not pending:
        return None
    return {
        "restaurant_id": pending.get("restaurant_id"),
        "restaurant_name": pending.get("restaurant_name"),
        "total": pending.get("total"),
        "requires_high_value_confirm": bool(pending.get("requires_high_value_confirm")),
        "high_value_prompted": bool(pending.get("high_value_prompted")),
        "expires_at": pending.get("expires_at"),
    }


def _build_llm_history(recent_messages: List[Any], user_message: str) -> List[LLMMessage]:
    history: List[LLMMessage] = []
    for msg in recent_messages:
        if msg.role in ("user", "assistant") and msg.content:
            history.append(LLMMessage(role=msg.role, content=msg.content))
    history.append(LLMMessage(role="user", content=user_message))
    return history


class GenieAgent:
    """Orchestrates multi-turn natural-language ordering over the real /mcp endpoint."""

    def __init__(
        self,
        *,
        provider: Optional[LLMProvider] = None,
        mcp_url: Optional[str] = None,
        max_tool_rounds: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> None:
        settings = get_settings()
        self._provider = provider
        self._mcp_url = mcp_url or settings.mcp_internal_url
        self._max_tool_rounds = max_tool_rounds or settings.llm_max_tool_rounds
        self._temperature = temperature if temperature is not None else settings.llm_temperature

    def _get_provider(self) -> LLMProvider:
        return self._provider if self._provider is not None else get_llm_provider()

    async def stream_turn(
        self,
        db: Session,
        *,
        user_context: UserContext,
        bearer_token: str,
        message: str,
        conversation_id: Optional[str] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Execute one multi-turn Genie conversation turn yielding streaming events."""
        started = time.perf_counter()
        user_text = (message or "").strip()
        if not user_text:
            yield {"event": "error", "data": {"error": "Message cannot be empty"}}
            return

        conv = get_or_create_conversation(
            db,
            user_context.user_id,
            conversation_id,
            initial_title=user_text[:60],
        )
        prior_messages = get_recent_dialogue_history(db, conv.id, limit=20)
        state = dict(conv.context_state or {})
        prefs = get_user_preference_memory(db, user_context.user_id)

        # Persist incoming user message first
        append_message(db, conv.id, role="user", content=user_text)

        # Capture pending confirmation & any explicit total-inclusive budget cap (e.g. "under 300")
        pending_before = dict(state["pending_confirmation"]) if state.get("pending_confirmation") else None
        explicit_max_total = extract_explicit_max_total(user_text)
        user_declined = is_explicit_decline(user_text)
        user_approved = bool(pending_before and is_explicit_order_approval(user_text))

        # If user explicitly declines a pending preview, invalidate it immediately
        if pending_before and user_declined:
            state = update_conversation_state(db, conv, {"pending_confirmation": None})
            pending_before = None

        time_ctx = classify_time_of_day()
        weather_ctx = fetch_weather_sync(
            city=user_context.city,
            lat=user_context.lat,
            lng=user_context.lng,
        )
        environment_context = {
            "meal_slot": time_ctx.meal_slot,
            "label": time_ctx.label,
            "local_time_ist": time_ctx.local_time_ist,
            "weather_condition": weather_ctx.condition,
            "temp_c": weather_ctx.temp_c,
            "weather_available": weather_ctx.available,
        }
        system_prompt = build_genie_system_prompt(
            user_context,
            conversation_state=state,
            preference_memory=prefs,
            environment_context=environment_context,
        )
        llm_messages = _build_llm_history(prior_messages, user_text)
        provider = self._get_provider()

        tool_trace: List[Dict[str, Any]] = []
        total_usage = TokenUsage()
        final_reply = ""

        async with open_mcp_tool_session(self._mcp_url, bearer_token) as mcp_session:
            discovered_tools = await mcp_session.discover_tools()

            for _round in range(self._max_tool_rounds):
                llm_resp = await provider.generate(
                    system_prompt=system_prompt,
                    messages=llm_messages,
                    tools=discovered_tools,
                    temperature=self._temperature,
                )
                total_usage.add(llm_resp.usage)

                if not llm_resp.tool_calls:
                    final_reply = llm_resp.text.strip()
                    break

                llm_messages.append(
                    LLMMessage(
                        role="assistant",
                        content=llm_resp.text,
                        tool_calls=llm_resp.tool_calls,
                        raw_content=llm_resp.raw_content,
                    )
                )

                round_results: List[ToolExecutionResult] = []
                for tc in llm_resp.tool_calls:
                    args = dict(tc.arguments or {})

                    # Enforce total-inclusive budget cap when user explicitly says "under ₹X"
                    if tc.name == "search_restaurants" and explicit_max_total is not None:
                        item_cap = max(
                            1,
                            int((explicit_max_total - (0 if explicit_max_total >= 524 else 40)) / 1.05),
                        )
                        existing_max = args.get("max_price")
                        if existing_max is None or int(existing_max) > item_cap:
                            args["max_price"] = item_cap

                    if tc.name == "add_to_cart" and explicit_max_total is not None:
                        dish_id_arg = str(args.get("dish_id") or "").strip()
                        qty_arg = max(1, int(args.get("quantity") or 1))
                        if dish_id_arg:
                            from app.models.catalog import Dish as _Dish
                            from app.services.pricing import calculate_order_pricing as _calc_pricing

                            _d = db.get(_Dish, dish_id_arg)
                            if _d is not None:
                                projected = _calc_pricing(_d.price * qty_arg)
                                if projected.total > explicit_max_total:
                                    item_cap = max(
                                        1,
                                        int(
                                            (explicit_max_total - (0 if explicit_max_total >= 524 else 40))
                                            / 1.05
                                        ),
                                    )
                                    blocked = {
                                        "error": (
                                            f"BUDGET_CAP_EXCEEDED: '{_d.name}' (₹{_d.price}×{qty_arg}) totals "
                                            f"₹{projected.total} (subtotal ₹{projected.subtotal} + delivery ₹{projected.delivery_fee} "
                                            f"+ GST ₹{projected.tax}), which exceeds the user's requested ₹{explicit_max_total} cap. "
                                            f"Pick a safe dish priced <= ₹{item_cap} or explain that no matching dish fits."
                                        )
                                    }
                                    trace = {
                                        "tool": "add_to_cart",
                                        "label": "Budget cap check (incl. delivery & GST)",
                                        "arguments": {"dish_id": dish_id_arg, "quantity": qty_arg},
                                        "is_error": True,
                                        "summary": f"Blocked: total ₹{projected.total} > ₹{explicit_max_total}",
                                        "latency_ms": 0,
                                    }
                                    tool_trace.append(trace)
                                    yield {"event": "trace", "data": trace}
                                    round_results.append(
                                        ToolExecutionResult(
                                            tool_call_id=tc.id,
                                            name=tc.name,
                                            content=blocked,
                                            is_error=True,
                                        )
                                    )
                                    continue

                    # HARD AGENT-LEVEL CONFIRMATION GATE (independent of LLM compliance)
                    if tc.name == "place_order":
                        if pending_before is None:
                            blocked = {
                                "error": (
                                    "BLOCKED_NO_ACTIVE_PREVIEW: Cannot place an order without an "
                                    "active preview and explicit user confirmation. Call preview_order, "
                                    "show the summary, and wait for the user's explicit approval."
                                )
                            }
                            trace = {
                                "tool": "place_order",
                                "label": "Blocked unconfirmed order",
                                "arguments": {},
                                "is_error": True,
                                "summary": "Order blocked: no active confirmed preview",
                                "latency_ms": 0,
                            }
                            tool_trace.append(trace)
                            yield {"event": "trace", "data": trace}
                            round_results.append(
                                ToolExecutionResult(
                                    tool_call_id=tc.id,
                                    name=tc.name,
                                    content=blocked,
                                    is_error=True,
                                )
                            )
                            continue

                        if not user_approved:
                            blocked = {
                                "error": (
                                    "BLOCKED_USER_APPROVAL_REQUIRED: The user has not explicitly "
                                    "approved placing this order yet. Ask for explicit confirmation "
                                    "before calling place_order."
                                )
                            }
                            trace = {
                                "tool": "place_order",
                                "label": "Waiting for user approval",
                                "arguments": {},
                                "is_error": True,
                                "summary": "Order blocked: explicit user approval required",
                                "latency_ms": 0,
                            }
                            tool_trace.append(trace)
                            yield {"event": "trace", "data": trace}
                            round_results.append(
                                ToolExecutionResult(
                                    tool_call_id=tc.id,
                                    name=tc.name,
                                    content=blocked,
                                    is_error=True,
                                )
                            )
                            continue

                        # Force server-bound confirmation_id from our trusted session state
                        args["confirmation_id"] = pending_before["confirmation_id"]
                        args["user_confirmed"] = True

                        if pending_before.get("requires_high_value_confirm"):
                            if not pending_before.get("high_value_prompted") or not is_explicit_high_value_approval(
                                user_text, pending_before.get("total")
                            ):
                                blocked = {
                                    "error": (
                                        f"BLOCKED_HIGH_VALUE_APPROVAL_REQUIRED: Total is ₹{pending_before.get('total')} "
                                        "(exceeds ₹2,000). Explicitly state the amount and obtain separate user "
                                        "approval before placing this order."
                                    )
                                }
                                pending_before["high_value_prompted"] = True
                                state = update_conversation_state(
                                    db, conv, {"pending_confirmation": pending_before}
                                )
                                trace = {
                                    "tool": "place_order",
                                    "label": "High-value approval required (> ₹2,000)",
                                    "arguments": {},
                                    "is_error": True,
                                    "summary": f"Order > ₹2,000 requires explicit approval (₹{pending_before.get('total')})",
                                    "latency_ms": 0,
                                }
                                tool_trace.append(trace)
                                yield {"event": "trace", "data": trace}
                                round_results.append(
                                    ToolExecutionResult(
                                        tool_call_id=tc.id,
                                        name=tc.name,
                                        content=blocked,
                                        is_error=True,
                                    )
                                )
                                continue
                            args["high_value_confirmed"] = True

                    result_dict, is_error, trace = await mcp_session.execute_tool(tc.name, args)
                    tool_trace.append(trace)
                    yield {"event": "trace", "data": trace}

                    # Persist safe tool record (redacted)
                    append_message(
                        db,
                        conv.id,
                        role="tool",
                        content=json.dumps(redact_sensitive_value(result_dict), ensure_ascii=False)[:4000],
                        tool_name=tc.name,
                        tool_payload=trace,
                    )

                    # Update conversation context state deterministically from tool outcomes
                    if not is_error:
                        if tc.name == "get_menu":
                            rest = result_dict.get("restaurant") or {}
                            if rest.get("id"):
                                state = update_conversation_state(
                                    db,
                                    conv,
                                    {
                                        "current_restaurant_id": rest["id"],
                                        "current_restaurant_name": rest.get("name"),
                                    },
                                )
                        elif tc.name == "add_to_cart":
                            cart = result_dict.get("cart") or {}
                            # Any cart modification invalidates prior order preview
                            state = update_conversation_state(
                                db,
                                conv,
                                {
                                    "current_restaurant_id": cart.get("restaurant_id"),
                                    "current_restaurant_name": cart.get("restaurant_name"),
                                    "pending_confirmation": None,
                                },
                            )
                            pending_before = None
                        elif tc.name == "preview_order":
                            new_pending = {
                                "confirmation_id": result_dict.get("confirmation_id"),
                                "restaurant_id": result_dict.get("restaurant_id"),
                                "restaurant_name": result_dict.get("restaurant_name"),
                                "total": result_dict.get("total"),
                                "requires_high_value_confirm": bool(
                                    result_dict.get("requires_high_value_confirm")
                                ),
                                "high_value_prompted": bool(
                                    result_dict.get("requires_high_value_confirm")
                                ),
                                "expires_at": result_dict.get("expires_at"),
                            }
                            state = update_conversation_state(
                                db, conv, {"pending_confirmation": new_pending}
                            )
                        elif tc.name == "place_order":
                            state = update_conversation_state(
                                db,
                                conv,
                                {
                                    "pending_confirmation": None,
                                    "current_order_id": result_dict.get("order_id"),
                                },
                            )
                            pending_before = None
                        elif tc.name == "track_order":
                            if result_dict.get("order_id"):
                                state = update_conversation_state(
                                    db, conv, {"current_order_id": result_dict["order_id"]}
                                )

                    round_results.append(
                        ToolExecutionResult(
                            tool_call_id=tc.id,
                            name=tc.name,
                            content=result_dict,
                            is_error=is_error,
                        )
                    )

                llm_messages.append(LLMMessage(role="tool", tool_results=round_results))
            else:
                final_reply = (
                    "I reached the maximum number of steps for this request. "
                    "Please let me know what you'd like to do next."
                )

        if not final_reply:
            final_reply = "I've updated your request. How would you like to proceed?"

        append_message(db, conv.id, role="assistant", content=final_reply)

        # Stream reply text in readable word chunks for SSE UI responsiveness
        for chunk in _chunk_text(final_reply):
            yield {"event": "delta", "data": {"text": chunk}}

        latency_ms = round((time.perf_counter() - started) * 1000)
        usage_payload = {
            "input_tokens": total_usage.input_tokens,
            "output_tokens": total_usage.output_tokens,
            "estimated_cost_usd": estimate_cost_usd(total_usage),
            "tool_calls": len(tool_trace),
        }
        yield {
            "event": "done",
            "data": {
                "conversation_id": conv.id,
                "reply": final_reply,
                "tool_trace": tool_trace,
                "pending_confirmation": _sanitize_pending_for_response(
                    state.get("pending_confirmation")
                ),
                "active_order_id": state.get("current_order_id"),
                "usage": usage_payload,
                "latency_ms": latency_ms,
            },
        }

    async def run_turn(
        self,
        db: Session,
        *,
        user_context: UserContext,
        bearer_token: str,
        message: str,
        conversation_id: Optional[str] = None,
    ) -> GenieTurnResult:
        """Execute one turn and return the aggregated GenieTurnResult."""
        final_data: Optional[Dict[str, Any]] = None
        async for evt in self.stream_turn(
            db,
            user_context=user_context,
            bearer_token=bearer_token,
            message=message,
            conversation_id=conversation_id,
        ):
            if evt["event"] == "done":
                final_data = evt["data"]
            elif evt["event"] == "error":
                raise ValueError(evt["data"].get("error", "Agent error"))

        assert final_data is not None
        return GenieTurnResult(
            conversation_id=final_data["conversation_id"],
            reply=final_data["reply"],
            tool_trace=final_data["tool_trace"],
            pending_confirmation=final_data["pending_confirmation"],
            active_order_id=final_data["active_order_id"],
            usage=final_data["usage"],
            latency_ms=final_data["latency_ms"],
        )


def _chunk_text(text: str, words_per_chunk: int = 8) -> List[str]:
    words = text.split(" ")
    chunks: List[str] = []
    for idx in range(0, len(words), words_per_chunk):
        piece = " ".join(words[idx : idx + words_per_chunk])
        if idx + words_per_chunk < len(words):
            piece += " "
        chunks.append(piece)
    return chunks or [""]
