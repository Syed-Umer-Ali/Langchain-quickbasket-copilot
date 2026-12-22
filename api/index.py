"""Vercel entry point for the QuickBasket customer assistant backend.

Vercel imports this module to find the ASGI `app`. Nothing heavy is created at
import time: the real model, Qdrant client, SQLite store and agent are built on
the first non-health request (or when `get_app()` is called), so builds, tests
and imports never need API keys or network access.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from starlette.responses import JSONResponse

_app: Any = None


def get_app() -> Any:
    """Build and cache the FastAPI app from settings on first use."""
    global _app
    if _app is None:
        from copilot.api import create_app

        _app = create_app()
    return _app


async def app(
    scope: dict[str, Any],
    receive: Callable[[], Awaitable[dict[str, Any]]],
    send: Callable[[dict[str, Any]], Awaitable[None]],
) -> None:
    """ASGI wrapper: answer health checks and lifespans without building the app."""
    scope_type = scope.get("type")
    if scope_type == "lifespan":
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if (
        scope_type == "http"
        and scope.get("path") == "/api/health"
        and scope.get("method") in ("GET", "HEAD")
    ):
        response = JSONResponse({"status": "ok"})
        await response(scope, receive, send)
        return
    await get_app()(scope, receive, send)
