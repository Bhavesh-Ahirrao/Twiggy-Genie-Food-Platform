"""End-to-end production smoke test verifying REST + Streamable HTTP /mcp + PostgreSQL.

Zero paid LLM calls (protects Gemini free-tier quota).

Usage (against deployed Render service):
    python -m app.evals.prod_smoke_test --base-url https://your-service.onrender.com

Usage (against local server connected to Neon PostgreSQL):
    python -m app.evals.prod_smoke_test --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any, Dict

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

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


def _parse_mcp(res: Any) -> Dict[str, Any]:
    assert not res.isError, f"MCP tool failed: {res.content}"
    if getattr(res, "structuredContent", None) and isinstance(res.structuredContent, dict):
        return dict(res.structuredContent)
    texts = [b.text for b in getattr(res, "content", []) if hasattr(b, "text")]
    return json.loads(texts[0]) if texts else {}


async def run_smoke_test(base_url: str, *, cleanup_cancel: bool = True) -> Dict[str, Any]:
    base = base_url.rstrip("/")
    mcp_url = f"{base}/mcp"
    checks: Dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Health check
        h = await client.get(f"{base}/health")
        assert h.status_code == 200, f"/health failed: {h.status_code} {h.text}"
        checks["health"] = h.json()

        # 2. Unauthenticated /mcp must return 401 (no redirect)
        unauth = await client.post(
            mcp_url,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            follow_redirects=False,
        )
        assert unauth.status_code == 401, f"Expected 401 on unauth /mcp, got {unauth.status_code}"
        checks["mcp_unauth_status"] = unauth.status_code

        # 3. Issue fresh eval token
        tok_resp = await client.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 800},
        )
        assert tok_resp.status_code == 200, f"/api/eval/token failed: {tok_resp.text}"
        token = tok_resp.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        checks["eval_token_issued"] = True

        async with httpx.AsyncClient(headers=headers, timeout=30.0) as mcp_http:
            async with streamable_http_client(mcp_url, http_client=mcp_http) as (r, w, _):
                async with ClientSession(r, w) as session:
                    await session.initialize()

                    # 4. Exact 8 MCP tool discovery
                    tool_names = {t.name for t in (await session.list_tools()).tools}
                    assert tool_names == EXPECTED_TOOLS, f"Unexpected tools: {tool_names}"
                    checks["mcp_tools_count"] = len(tool_names)

                    # 5. search_restaurants
                    sr = _parse_mcp(
                        await session.call_tool(
                            "search_restaurants",
                            {"city": "Bengaluru", "is_open": True, "dietary_preference": "veg", "limit": 5},
                        )
                    )
                    assert sr["total"] > 0, "Expected open Bengaluru veg restaurants"
                    checks["search_total"] = sr["total"]

                    # 6. get_menu (R001) + find safe veg peanut-free dish
                    menu = _parse_mcp(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
                    assert menu["restaurant"]["id"] == "R001" and menu["total_dishes"] == 25
                    safe_dish = next(
                        (d for d in menu["dishes"] if d.get("is_available") and d.get("is_safe_for_user") is True),
                        None,
                    )
                    assert safe_dish is not None, "No safe veg peanut-free dish on R001"
                    checks["menu_r001_dishes"] = menu["total_dishes"]

                    # 7. add_to_cart & view_cart (verify exact match with REST GET /api/cart)
                    _parse_mcp(await session.call_tool("add_to_cart", {"dish_id": safe_dish["id"], "quantity": 1}))
                    mcp_cart = _parse_mcp(await session.call_tool("view_cart", {}))
                    rest_cart = (await client.get(f"{base}/api/cart", headers=headers)).json()
                    assert mcp_cart["cart_id"] == rest_cart["cart_id"]
                    assert mcp_cart["total"] == rest_cart["total"]
                    checks["cart_sync_total"] = mcp_cart["total"]

                    # 8. preview_order & place_order
                    prev = _parse_mcp(await session.call_tool("preview_order", {}))
                    cid = prev["confirmation_id"]
                    order = _parse_mcp(await session.call_tool("place_order", {"confirmation_id": cid}))
                    order_id = order["order_id"]
                    assert order["status"] == "PLACED"
                    checks["order_id"] = order_id

                    # 9. Confirmation replay MUST fail
                    replay = await session.call_tool("place_order", {"confirmation_id": cid})
                    assert replay.isError is True, "Reused confirmation_id MUST fail!"
                    checks["replay_blocked"] = True

                    # 10. Verify persisted in REST DB & track_order
                    r_order = await client.get(f"{base}/api/orders/{order_id}", headers=headers)
                    assert r_order.status_code == 200 and r_order.json()["id"] == order_id
                    tracked = _parse_mcp(await session.call_tool("track_order", {"order_id": order_id}))
                    assert tracked["order_id"] == order_id
                    checks["track_status"] = tracked["status"]

                    # 11. Cancel order & confirm REST consistency
                    if cleanup_cancel:
                        cancelled = _parse_mcp(
                            await session.call_tool("cancel_order", {"order_id": order_id, "reason": "Smoke test cleanup"})
                        )
                        assert cancelled["status"] == "CANCELLED"
                        r_after = await client.get(f"{base}/api/orders/{order_id}", headers=headers)
                        assert r_after.json()["status"] == "CANCELLED"
                        checks["cancelled_status"] = r_after.json()["status"]

    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description="Twiggy Genie production smoke test")
    parser.add_argument("--base-url", required=True, help="Deployed API base URL (e.g. https://...onrender.com)")
    parser.add_argument("--no-cancel", action="store_true", help="Leave smoke-test order active")
    args = parser.parse_args()

    result = asyncio.run(run_smoke_test(args.base_url, cleanup_cancel=not args.no_cancel))
    print(json.dumps({"status": "PASS", "checks": result}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
