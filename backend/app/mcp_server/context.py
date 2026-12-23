"""Per-request authenticated ContextVars for MCP tool execution."""

from contextvars import ContextVar
from typing import Optional

from sqlalchemy.orm import Session, sessionmaker

from app.services.auth_service import UserContext

# Populated exclusively by MCPBearerAuthASGIApp after validating Authorization: Bearer <token>.
# Tools NEVER accept user_id from LLM or external client arguments.
_mcp_user_context: ContextVar[Optional[UserContext]] = ContextVar(
    "mcp_user_context",
    default=None,
)

# Optional per-request DB session factory override (used by isolated test harnesses)
_mcp_session_factory: ContextVar[Optional[sessionmaker[Session]]] = ContextVar(
    "mcp_session_factory",
    default=None,
)


def set_mcp_request_context(
    user_context: UserContext,
    session_factory: Optional[sessionmaker[Session]] = None,
):
    u_tok = _mcp_user_context.set(user_context)
    s_tok = _mcp_session_factory.set(session_factory)
    return u_tok, s_tok


def reset_mcp_request_context(tokens) -> None:
    u_tok, s_tok = tokens
    _mcp_user_context.reset(u_tok)
    _mcp_session_factory.reset(s_tok)


def require_mcp_user_context() -> UserContext:
    ctx = _mcp_user_context.get()
    if ctx is None:
        raise PermissionError("Unauthenticated MCP request: valid Bearer token required")
    return ctx


def get_mcp_session_factory() -> sessionmaker[Session]:
    from app.db.session import get_session_factory

    override = _mcp_session_factory.get()
    return override if override is not None else get_session_factory()
