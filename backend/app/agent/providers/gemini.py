"""Google Gemini API provider using the official `google-genai` SDK with function calling."""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from typing import Any, Dict, List
import uuid

from google import genai
from google.genai import types

from app.agent.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    TokenUsage,
    ToolCall,
    ToolDefinition,
)

logger = logging.getLogger(__name__)


_RETRY_DELAY_RE = re.compile(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)s|retryDelay['\"]?\s*[:=]\s*['\"]?([0-9]+(?:\.[0-9]+)?)s?", re.IGNORECASE)


def _extract_retry_delay_seconds(error_text: str, attempt: int) -> float:
    """Respect server-suggested retry delay on 429/503 with bounded jitter."""
    match = _RETRY_DELAY_RE.search(error_text or "")
    if match:
        raw = match.group(1) or match.group(2)
        try:
            return min(60.0, max(2.0, float(raw) + random.uniform(0.5, 2.0)))
        except ValueError:
            pass
    return min(60.0, (12.0 * (2 ** attempt)) + random.uniform(0.5, 2.0))


def _is_retryable_error(error_text: str) -> bool:
    low = (error_text or "").lower()
    return any(
        token in low
        for token in ("429", "resource_exhausted", "503", "unavailable", "rate limit")
    )


def _to_gemini_tools(tools: List[ToolDefinition]) -> List[types.Tool]:
    """Convert discovered MCP JSON Schema tool definitions to Gemini FunctionDeclarations."""
    if not tools:
        return []
    declarations: List[types.FunctionDeclaration] = []
    for tool in tools:
        schema = dict(tool.input_schema or {"type": "object", "properties": {}})
        # Strip JSON Schema keys unsupported by some Gemini endpoints if present
        schema.pop("$schema", None)
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description,
                parameters_json_schema=schema,
            )
        )
    return [types.Tool(function_declarations=declarations)]


def _to_gemini_contents(messages: List[LLMMessage]) -> List[types.Content]:
    contents: List[types.Content] = []
    for msg in messages:
        if msg.raw_content is not None:
            contents.append(msg.raw_content)
            continue

        if msg.role == "user":
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=msg.content)],
                )
            )
        elif msg.role == "assistant":
            parts: List[types.Part] = []
            if msg.content:
                parts.append(types.Part.from_text(text=msg.content))
            for tc in msg.tool_calls:
                parts.append(
                    types.Part.from_function_call(
                        name=tc.name,
                        args=dict(tc.arguments or {}),
                    )
                )
            if parts:
                contents.append(types.Content(role="model", parts=parts))
        elif msg.role == "tool":
            parts = [
                types.Part.from_function_response(
                    name=tr.name,
                    response=tr.content if isinstance(tr.content, dict) else {"result": tr.content},
                )
                for tr in msg.tool_results
            ]
            if parts:
                contents.append(types.Content(role="user", parts=parts))
    return contents


class GeminiProvider(LLMProvider):
    """Gemini API function-calling adapter via official `google-genai` SDK."""

    provider_name = "gemini"

    def __init__(self, *, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        if not api_key or "replace-with" in api_key.lower():
            raise LLMProviderError(
                "GEMINI_API_KEY is not configured. Set a valid Gemini API key in your .env file."
            )
        self._model = model
        self._client = genai.Client(api_key=api_key)

    def _call_sync(
        self,
        *,
        system_prompt: str,
        messages: List[LLMMessage],
        tools: List[ToolDefinition],
        temperature: float,
    ) -> LLMResponse:
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=_to_gemini_tools(tools) if tools else None,
            temperature=temperature,
        )
        contents = _to_gemini_contents(messages)

        # Retries wrap ONLY the read-only LLM inference call; MCP tools & orders are NEVER retried here.
        response = None
        last_exc: Exception | None = None
        max_attempts = 5
        for attempt in range(max_attempts):
            try:
                response = self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                )
                break
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                if _is_retryable_error(msg) and attempt < max_attempts - 1:
                    wait_s = _extract_retry_delay_seconds(msg, attempt)
                    logger.warning(
                        "Gemini transient error (attempt %d/%d); backing off %.1fs",
                        attempt + 1,
                        max_attempts,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    continue
                logger.error("Gemini API error: %s", type(exc).__name__)
                raise LLMProviderError(f"Gemini API request failed: {exc}") from exc

        if response is None:
            raise LLMProviderError(f"Gemini API request failed: {last_exc}") from last_exc

        tool_calls: List[ToolCall] = []
        if response.function_calls:
            for fc in response.function_calls:
                tool_calls.append(
                    ToolCall(
                        id=getattr(fc, "id", None) or f"fc_{uuid.uuid4().hex[:12]}",
                        name=fc.name,
                        arguments=dict(fc.args or {}),
                    )
                )

        text_parts: List[str] = []
        raw_content = response.candidates[0].content if response.candidates else None
        if raw_content and getattr(raw_content, "parts", None):
            for part in raw_content.parts:
                part_text = getattr(part, "text", None)
                if part_text and not getattr(part, "thought", False):
                    text_parts.append(part_text)
        text = "".join(text_parts)

        usage_meta = getattr(response, "usage_metadata", None)
        usage = TokenUsage(
            input_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
        )

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            usage=usage,
            model=self._model,
            provider=self.provider_name,
            raw_content=raw_content,
        )

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: List[LLMMessage],
        tools: List[ToolDefinition],
        temperature: float = 0.2,
    ) -> LLMResponse:
        return await asyncio.to_thread(
            self._call_sync,
            system_prompt=system_prompt,
            messages=messages,
            tools=tools,
            temperature=temperature,
        )
