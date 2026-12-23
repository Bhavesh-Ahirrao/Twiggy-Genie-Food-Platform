"""Real MCP Streamable HTTP client used by Genie to discover and invoke /mcp tools."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import logging
import time
from typing import Any, AsyncIterator, Dict, List

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.providers.base import ToolDefinition
from app.agent.sanitizer import redact_sensitive_value, sanitize_tool_output_for_llm

logger = logging.getLogger(__name__)

# Human-readable labels displayed in tool-call traces (never expose secrets)
TOOL_TRACE_LABELS: Dict[str, str] = {
    "search_restaurants": "Searching restaurants",
    "get_menu": "Loading menu & checking dietary info",
    "add_to_cart": "Adding dishes to cart",
    "view_cart": "Calculating cart totals",
    "preview_order": "Preparing order preview",
    "place_order": "Placing confirmed order",
    "track_order": "Checking order status",
    "cancel_order": "Cancelling order",
}


def _extract_result_dict(result: Any) -> Dict[str, Any]:
    if getattr(result, "structuredContent", None) and isinstance(result.structuredContent, dict):
        return dict(result.structuredContent)
    texts = [b.text for b in getattr(result, "content", []) if hasattr(b, "text")]
    if not texts:
        return {}
    raw = texts[0]
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"result": parsed}
    except json.JSONDecodeError:
        if getattr(result, "isError", False):
            return {"error": raw}
        return {"text": raw}


class MCPToolSession:
    """Thin wrapper around an authenticated official MCP ClientSession."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def discover_tools(self) -> List[ToolDefinition]:
        resp = await self._session.list_tools()
        return [
            ToolDefinition(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.inputSchema or {"type": "object", "properties": {}}),
            )
            for tool in resp.tools
        ]

    async def execute_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
        """Execute a real MCP tool and return (sanitized_result, is_error, trace_entry)."""
        started = time.perf_counter()
        result = await self._session.call_tool(tool_name, arguments or {})
        latency_ms = round((time.perf_counter() - started) * 1000)

        is_error = bool(getattr(result, "isError", False))
        raw_dict = _extract_result_dict(result)
        sanitized_dict = (
            raw_dict if is_error else sanitize_tool_output_for_llm(tool_name, raw_dict)
        )

        # Build safe, redacted human-readable trace entry (never leaks tokens/keys/confirmation secrets)
        trace_args = redact_sensitive_value(arguments or {})
        if isinstance(trace_args, dict) and "confirmation_id" in trace_args:
            trace_args["confirmation_id"] = "[REDACTED_CONFIRMATION]"

        summary = "Failed" if is_error else "Completed"
        if not is_error:
            if tool_name == "search_restaurants":
                summary = f"Found {raw_dict.get('total', 0)} matching restaurants"
            elif tool_name == "get_menu":
                summary = f"Loaded {raw_dict.get('total_dishes', 0)} dishes"
            elif tool_name == "add_to_cart":
                cart = raw_dict.get("cart") or {}
                summary = f"Cart updated (₹{cart.get('total', 0)})"
            elif tool_name == "view_cart":
                summary = f"Cart has {len(raw_dict.get('items') or [])} items (₹{raw_dict.get('total', 0)})"
            elif tool_name == "preview_order":
                summary = f"Preview ready (₹{raw_dict.get('total', 0)})"
            elif tool_name == "place_order":
                summary = f"Order placed ({raw_dict.get('order_id', '')})"
            elif tool_name == "track_order":
                summary = f"Status: {raw_dict.get('status', 'UNKNOWN')}"
            elif tool_name == "cancel_order":
                summary = f"Order cancelled ({raw_dict.get('status', 'CANCELLED')})"
        elif raw_dict.get("error"):
            summary = str(raw_dict["error"])[:180]

        trace = {
            "tool": tool_name,
            "label": TOOL_TRACE_LABELS.get(tool_name, tool_name),
            "arguments": trace_args,
            "is_error": is_error,
            "summary": str(redact_sensitive_value(summary)),
            "latency_ms": latency_ms,
        }
        return sanitized_dict, is_error, trace


@asynccontextmanager
async def open_mcp_tool_session(
    mcp_url: str,
    bearer_token: str,
    *,
    timeout_seconds: float = 30.0,
) -> AsyncIterator[MCPToolSession]:
    """Open an authenticated Streamable HTTP MCP ClientSession forwarding the user's Bearer token."""
    headers = {"Authorization": f"Bearer {bearer_token}"}
    async with httpx.AsyncClient(headers=headers, timeout=timeout_seconds) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield MCPToolSession(session)
