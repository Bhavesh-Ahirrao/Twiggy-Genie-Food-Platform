"""Pure-ASGI Bearer authentication middleware protecting the exact /mcp endpoint."""

from __future__ import annotations

import json
import logging
from typing import Callable, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.deps import resolve_user_from_token
from app.mcp_server.context import reset_mcp_request_context, set_mcp_request_context
from app.services.auth_service import build_user_context

logger = logging.getLogger(__name__)


async def _send_json_error(send: Send, status_code: int, message: str, code: str) -> None:
    body = json.dumps({"error": message, "detail": message, "code": code}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if status_code == 401:
        headers.append((b"www-authenticate", b'Bearer realm="twiggy-genie-mcp"'))
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _extract_bearer_token(scope: Scope) -> Optional[str]:
    for raw_name, raw_val in scope.get("headers", []):
        if raw_name.lower() == b"authorization":
            value = raw_val.decode("latin-1").strip()
            parts = value.split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                return parts[1].strip()
            return ""
    return None


class MCPBearerAuthASGIApp:
    """Wrap FastMCP's StreamableHTTPASGIApp to enforce Bearer auth on every request."""

    def __init__(
        self,
        inner_app: ASGIApp,
        *,
        session_factory_provider: Optional[Callable[[], sessionmaker[Session]]] = None,
    ) -> None:
        self._inner_app = inner_app
        self._session_factory_provider = session_factory_provider

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._inner_app(scope, receive, send)
            return

        raw_token = _extract_bearer_token(scope)
        if not raw_token:
            await _send_json_error(
                send,
                401,
                "Missing or malformed Authorization: Bearer <token> header",
                "UNAUTHORIZED",
            )
            return

        session_factory = (
            self._session_factory_provider()
            if self._session_factory_provider is not None
            else None
        )
        if session_factory is None:
            from app.db.session import get_session_factory

            session_factory = get_session_factory()

        try:
            with session_factory() as db:
                user = resolve_user_from_token(db, raw_token)
                user_ctx = build_user_context(user)
        except HTTPException as exc:
            await _send_json_error(send, exc.status_code, str(exc.detail), "UNAUTHORIZED")
            return
        except Exception:
            logger.exception("Unexpected error validating MCP bearer token")
            await _send_json_error(send, 500, "Authentication service error", "AUTH_ERROR")
            return

        tokens = set_mcp_request_context(user_ctx, session_factory)
        try:
            await self._inner_app(scope, receive, send)
        finally:
            reset_mcp_request_context(tokens)
