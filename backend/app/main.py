"""FastAPI application entrypoint for Twiggy Genie (REST API + exact /mcp server)."""

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    auth,
    cart,
    eval as eval_router,
    genie,
    group_orders,
    orders,
    profile,
    recommendations,
    restaurants,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.mcp_server.server import build_mcp_server, create_authenticated_mcp_route
from app.services.exceptions import CommerceError
from app.services.order_simulator import run_order_simulator_loop

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Application factory creating the unified FastAPI + MCP ASGI server."""
    settings = get_settings()
    configure_logging(settings.log_level)

    mcp_server = build_mcp_server()
    # Must initialize streamable_http_app() before accessing session_manager
    mcp_route = create_authenticated_mcp_route(
        mcp_server,
        session_factory_provider=lambda: getattr(app.state, "mcp_session_factory", None),
    )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        """Manage MCP StreamableHTTPSessionManager and background order simulator lifecycles."""
        stop_event = asyncio.Event()
        sim_task = None

        if settings.order_simulator_enabled and settings.app_env.lower() != "test":
            sim_task = asyncio.create_task(
                run_order_simulator_loop(settings.order_simulator_step_seconds, stop_event)
            )
        async with mcp_server.session_manager.run():
            try:
                yield
            finally:
                stop_event.set()
                if sim_task is not None:
                    try:
                        await asyncio.wait_for(sim_task, timeout=5)
                    except asyncio.TimeoutError:
                        sim_task.cancel()

    app = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description=(
            "AI-Powered Food Ordering Platform using Model Context Protocol (MCP). "
            "Unified REST API (/api/*) and authenticated Streamable HTTP MCP endpoint (/mcp)."
        ),
        lifespan=lifespan,
    )
    app.state.mcp_server = mcp_server
    app.state.mcp_session_factory = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Idempotency-Key",
            "Mcp-Session-Id",
            "MCP-Protocol-Version",
        ],
        expose_headers=["Mcp-Session-Id"],
    )

    @app.exception_handler(CommerceError)
    async def handle_commerce_error(_request: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.message,
                "detail": exc.message,
                "code": exc.code,
                "details": exc.details,
            },
        )

    @app.get("/health", tags=["System"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name, "mcp_endpoint": "/mcp"}

    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(eval_router.router)
    app.include_router(restaurants.router)
    app.include_router(recommendations.router)
    app.include_router(cart.router)
    app.include_router(orders.router)
    app.include_router(group_orders.router)
    app.include_router(genie.router)

    # Mount Streamable HTTP MCP server at EXACTLY /mcp (no 307 redirect, no /mcp/mcp)
    app.router.routes.append(mcp_route)

    return app


app = create_app()
