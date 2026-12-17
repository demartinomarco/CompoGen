"""Generation service (PLAN §3.1, M1): prompt construction (Few-shot × CoT × RAG), direct and agentic
generation, name suggestion.

- ``POST /v1/generate``: validates the request (§3.5 constraints, 422), applies the leak filter, runs the
  generation and returns a ``GenerationRecord`` (JSON), or an SSE stream of ``GenerationEvent``s with
  ``Accept: text/event-stream`` (wire format in ``domains/contracts/generation.py`` and
  ``docs/m1_prompting.md``).
- ``POST /v1/suggest-name``: a short title for a specification (default: the catalog's generation model).

Run: ``uvicorn uml_generator.services.generation.app:app``.
"""
from __future__ import annotations

import contextlib
import json
import threading
from collections.abc import AsyncIterator, Iterator
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from uml_generator.domains.capabilities import ModelCatalog
from uml_generator.domains.constraints import ConstraintViolationError
from uml_generator.domains.contracts.common import ErrorDetail
from uml_generator.domains.contracts.generation import (
    GenerationEvent,
    GenerationRecord,
    GenerationRequest,
    SuggestNameRequest,
    SuggestNameResponse,
)
from uml_generator.domains.contracts.issues import ConstraintViolationResponse
from uml_generator.env import load_project_env
from uml_generator.inference.mcp_tool_provider import require_service_tool_backend
from uml_generator.services.common import create_service_app, get_model_catalog
from uml_generator.services.generation.engine import GenerationEngine, GenerationFailed, redact

app = create_service_app(
    "generation",
    title="CompoGen generation service",
    description="Few-shot / CoT / RAG prompting, direct and agentic generation, name suggestion.",
)


@contextlib.asynccontextmanager
async def lifespan(_app: Any) -> AsyncIterator[None]:
    """Fail fast: the service refuses ``AGENTIC_TOOL_BACKEND=inprocess`` (not leak-safe, CLI only)."""
    load_project_env()
    require_service_tool_backend()
    yield


app.router.lifespan_context = lifespan

_ENGINE: GenerationEngine | None = None
_ENGINE_LOCK = threading.Lock()


def get_engine() -> GenerationEngine:
    """FastAPI dependency: the process-wide engine (its ``GenerationService`` is created on first use)."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = GenerationEngine.create_default()
        return _ENGINE


_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"model": ConstraintViolationResponse, "description": "Constraint violation (PLAN §3.5)."},
    502: {"model": ErrorDetail, "description": "The model call failed."},
    503: {"model": ErrorDetail, "description": "No client/model is configured for the requested host."},
}

SSE_MEDIA_TYPE = "text/event-stream"


def encode_sse(events: Iterator[GenerationEvent]) -> Iterator[str]:
    """``id`` / ``event`` / ``data`` frames; ``data`` is the ``{type, data}`` JSON envelope."""
    for index, event in enumerate(events, start=1):
        payload = json.dumps(event.model_dump(mode="json"), ensure_ascii=False)
        yield f"id: {index}\nevent: {event.type}\ndata: {payload}\n\n"


@app.post(
    "/v1/generate",
    response_model=GenerationRecord,
    responses={
        **_ERRORS,
        200: {
            "description": "A GenerationRecord (JSON), or with `Accept: text/event-stream` an SSE stream of "
            "`status`, `thinking`, `tool_call`, `tool_result`, `output` events ending with one `record` or "
            "`error` event (schema: `GenerationEvent`).",
            "content": {SSE_MEDIA_TYPE: {"schema": {"type": "string"}}},
        },
    },
    tags=["generation"],
    summary="Generate a diagram",
)
def generate(
    body: GenerationRequest,
    request: Request,
    catalog: ModelCatalog = Depends(get_model_catalog),
    engine: GenerationEngine = Depends(get_engine),
) -> Any:
    resolved = engine.resolve(body, catalog)  # ConstraintViolationError -> 422 (service handler)
    if SSE_MEDIA_TYPE in request.headers.get("accept", ""):
        return StreamingResponse(
            encode_sse(engine.run(resolved)),
            media_type=SSE_MEDIA_TYPE,
            headers={"cache-control": "no-cache, no-transform", "x-accel-buffering": "no"},
        )
    try:
        return engine.collect(engine.run(resolved))
    except GenerationFailed as exc:
        raise HTTPException(status_code=exc.error.status_code or 502, detail=exc.error.message) from exc


@app.post(
    "/v1/suggest-name",
    response_model=SuggestNameResponse,
    responses=_ERRORS,
    tags=["generation"],
    summary="Suggest a title for a specification",
)
def suggest_name(
    body: SuggestNameRequest,
    catalog: ModelCatalog = Depends(get_model_catalog),
    engine: GenerationEngine = Depends(get_engine),
) -> SuggestNameResponse:
    try:
        return SuggestNameResponse(name=engine.suggest_name(body, catalog))
    except ConstraintViolationError:
        raise
    except LookupError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - model call failures
        if "No inference client registered" in str(exc):
            raise HTTPException(status_code=503, detail=redact(str(exc))) from exc
        raise HTTPException(status_code=502, detail=f"Name suggestion failed ({type(exc).__name__}).") from exc
