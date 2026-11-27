"""Gateway / core API (PLAN §3.1, M5): auth, users, persistence, rate limits, constraint validation and
routing to the generation, evaluation and search services.

Configuration: environment variables documented in ``uml_generator.gateway.config`` and
``docs/m5_gateway.md``. ``create_app(settings, transport=...)`` builds an app with explicit settings (tests
pass an ``httpx.MockTransport`` for the downstream services); the module-level ``app`` reads the
environment (project ``.env``) on first use.

Run: ``uvicorn uml_generator.services.api.app:app --proxy-headers``.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from uml_generator.gateway.clients import ServiceUnavailable
from uml_generator.gateway.config import GatewaySettings
from uml_generator.gateway.runtime import Gateway
from uml_generator.gateway.users import AccountError
from uml_generator.services.api import routes
from uml_generator.services.api.deps import ensure_gateway
from uml_generator.services.common import create_service_app


class BodySizeLimit:
    """Reject request bodies above ``MAX_REQUEST_BYTES`` with 413 (by Content-Length, and while streaming
    for chunked uploads), so saved records, snapshots and proxied payloads stay bounded."""

    def __init__(self, app: Any, gateway_app: FastAPI):
        self.app = app
        self.gateway_app = gateway_app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = ensure_gateway(self.gateway_app).settings.max_request_bytes
        length = dict(scope.get("headers") or []).get(b"content-length")
        if length is not None and length.isdigit() and int(length) > limit:
            await self._reject(scope, receive, send, limit)
            return
        received = 0

        async def limited_receive() -> Any:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # FastAPI re-raises HTTPExceptions from body reading
                    raise HTTPException(413, f"Request body larger than {limit} bytes.")
            return message

        await self.app(scope, limited_receive, send)

    @staticmethod
    async def _reject(scope: Any, receive: Any, send: Any, limit: int) -> None:
        response = JSONResponse(status_code=413, content={"detail": f"Request body larger than {limit} bytes."})
        await response(scope, receive, send)


def create_app(settings: GatewaySettings | None = None, *,
               transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        gateway = getattr(app.state, "gateway", None)
        if gateway is not None:
            await gateway.aclose()

    app = create_service_app(
        "api",
        title="CompoGen API gateway",
        description="Auth, users, saved generations/evaluations, feedback, capabilities, rate limits, and "
        "routing to the generation, evaluation and search services. Authenticate with "
        "`Authorization: Bearer <session token>` (from `POST /v1/auth/login`) or the session cookie.",
    )
    app.router.lifespan_context = lifespan
    app.state.gateway = Gateway(settings, transport=transport) if settings is not None else None

    @app.exception_handler(ServiceUnavailable)
    async def _service_unavailable(_request: Request, exc: ServiceUnavailable) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(AccountError)
    async def _account_error(_request: Request, exc: AccountError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    app.include_router(routes.router)
    app.add_middleware(BodySizeLimit, gateway_app=app)
    return app


app = create_app()

__all__: list[Any] = ["app", "create_app"]
