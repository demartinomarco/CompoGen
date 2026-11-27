"""HTTP clients for the compute services (generation, evaluation, search).

The gateway forwards validated requests and passes responses through unchanged: JSON bodies and status
codes (including the downstream 422 ``ConstraintViolationResponse``), and SSE streams byte by byte.
Unreachable services map to 503, timeouts to 504.
"""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from uml_generator.gateway.config import GatewaySettings

logger = logging.getLogger(__name__)

# Response headers worth passing through (hop-by-hop and length headers are recomputed).
_PASS_HEADERS = ("content-type", "cache-control", "retry-after", "x-request-id")


# Same envelope as the generation service's ``ErrorEvent`` (``{type: "error", data: ErrorData}``).
_STREAM_ERROR_FRAME = (
    "event: error\ndata: "
    + json.dumps({"type": "error", "data": {"error_type": "UpstreamError",
                                            "message": "The upstream stream was interrupted.", "status_code": 502}})
    + "\n\n"
).encode()


class ServiceUnavailable(Exception):
    def __init__(self, service: str, status_code: int, message: str):
        super().__init__(message)
        self.service = service
        self.status_code = status_code
        self.message = message


@dataclass
class ServiceClient:
    name: str
    client: httpx.AsyncClient

    async def request(self, method: str, path: str, *, json: Any = None,
                      params: dict[str, Any] | None = None) -> httpx.Response:
        try:
            return await self.client.request(method, path, json=json, params=params)
        except httpx.TimeoutException as exc:
            raise ServiceUnavailable(self.name, 504, f"The {self.name} service timed out.") from exc
        except httpx.TransportError as exc:
            raise ServiceUnavailable(self.name, 503, f"The {self.name} service is unavailable.") from exc

    async def forward(self, method: str, path: str, *, json: Any = None,
                      params: dict[str, Any] | None = None) -> Response:
        """Forward a request and return the downstream response as is (status, body, content type)."""
        upstream = await self.request(method, path, json=json, params=params)
        return passthrough(upstream)

    async def stream(self, method: str, path: str, *, json: Any = None,
                     headers: dict[str, str] | None = None) -> Response:
        """Forward a request whose response is streamed (SSE).

        A 2xx response is relayed chunk by chunk; an error response is read fully and returned as is.
        """
        request = self.client.build_request(method, path, json=json, headers=headers)
        try:
            upstream = await self.client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            raise ServiceUnavailable(self.name, 504, f"The {self.name} service timed out.") from exc
        except httpx.TransportError as exc:
            raise ServiceUnavailable(self.name, 503, f"The {self.name} service is unavailable.") from exc

        if upstream.status_code >= 400:
            try:
                await upstream.aread()
            finally:
                await upstream.aclose()
            return passthrough(upstream)

        async def body() -> AsyncIterator[bytes]:
            # Relay whole frames only, so that an interruption never leaves a truncated frame on the wire.
            buffer = b""
            try:
                async for chunk in upstream.aiter_bytes():  # decoded: content-encoding is not relayed
                    buffer += chunk
                    cut = max(buffer.rfind(b"\n\n"), buffer.rfind(b"\r\n\r\n"))
                    if cut >= 0:
                        end = cut + (4 if buffer.startswith(b"\r\n\r\n", cut) else 2)
                        yield buffer[:end]
                        buffer = buffer[end:]
                if buffer:
                    yield buffer
            except httpx.HTTPError as exc:  # the stream broke mid-way: report it as a final SSE event
                logger.warning("%s stream interrupted: %s", self.name, type(exc).__name__)
                yield _STREAM_ERROR_FRAME
            finally:  # also on client disconnect: stop the downstream generation
                await upstream.aclose()

        headers_out = {k: v for k, v in upstream.headers.items() if k.lower() in _PASS_HEADERS}
        headers_out.setdefault("cache-control", "no-cache")
        headers_out["x-accel-buffering"] = "no"
        return StreamingResponse(
            body(),
            status_code=upstream.status_code,
            headers=headers_out,
            media_type=upstream.headers.get("content-type", "text/event-stream"),
            background=BackgroundTask(upstream.aclose),
        )


def passthrough(upstream: httpx.Response) -> Response:
    headers = {k: v for k, v in upstream.headers.items() if k.lower() in _PASS_HEADERS and k.lower() != "content-type"}
    content_type = upstream.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            return JSONResponse(status_code=upstream.status_code, content=upstream.json(), headers=headers)
        except ValueError:
            pass
    if upstream.status_code >= 400 and not content_type:
        return JSONResponse(status_code=upstream.status_code,
                            content={"detail": upstream.text or "Upstream error."}, headers=headers)
    return Response(content=upstream.content, status_code=upstream.status_code, headers=headers,
                    media_type=content_type or None)


class ServiceClients:
    """The three downstream clients. ``transport`` lets tests plug in an ``httpx.MockTransport``."""

    def __init__(self, settings: GatewaySettings, transport: httpx.AsyncBaseTransport | None = None):
        def make(name: str, base_url: str, read_timeout: float) -> ServiceClient:
            timeout = httpx.Timeout(read_timeout, connect=10.0)
            return ServiceClient(name, httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout,
                                                         transport=transport))

        self.generation = make("generation", settings.generation_url, settings.generation_timeout)
        self.evaluation = make("evaluation", settings.evaluation_url, settings.service_timeout)
        self.search = make("search", settings.search_url, settings.service_timeout)

    async def aclose(self) -> None:
        for service in (self.generation, self.evaluation, self.search):
            await service.client.aclose()
