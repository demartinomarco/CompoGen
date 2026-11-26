"""Generation service (PLAN §3.1, M1/M4): prompt construction, direct and agentic generation.

Skeleton: ``/health`` plus typed placeholders. Requests are already validated against the §3.5
constraints (422 with ``ConstraintViolationResponse``) before the 501.

Run: ``uvicorn uml_generator.services.generation.app:app``.
"""
from __future__ import annotations

from typing import Any

from fastapi import Depends

from uml_generator.domains.capabilities import ModelCatalog
from uml_generator.domains.constraints import validate_or_raise
from uml_generator.domains.contracts.generation import (
    GenerationRecord,
    GenerationRequest,
    SuggestNameRequest,
    SuggestNameResponse,
)
from uml_generator.domains.contracts.issues import ConstraintViolationResponse
from uml_generator.services.common import (
    NOT_IMPLEMENTED,
    create_service_app,
    get_model_catalog,
    not_implemented,
)

app = create_service_app(
    "generation",
    title="CompoGen generation service",
    description="Few-shot / CoT / RAG prompting, direct and agentic generation, name suggestion.",
)

_GENERATE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_IMPLEMENTED,
    422: {"model": ConstraintViolationResponse, "description": "Constraint violation (PLAN §3.5)."},
}


@app.post(
    "/v1/generate",
    response_model=GenerationRecord,
    responses=_GENERATE_RESPONSES,
    tags=["generation"],
    summary="Generate a diagram",
    description="Returns a GenerationRecord. With `Accept: text/event-stream` the response is an SSE "
    "stream of `thinking`, `tool_call`, `tool_result`, `output`, `metadata` and `done` events (M1/M4).",
)
def generate(
    body: GenerationRequest, catalog: ModelCatalog = Depends(get_model_catalog)
) -> GenerationRecord:
    validate_or_raise(body, catalog)
    not_implemented("M1")


@app.post(
    "/v1/suggest-name",
    response_model=SuggestNameResponse,
    responses=NOT_IMPLEMENTED,
    tags=["generation"],
    summary="Suggest a title for a specification",
)
def suggest_name(body: SuggestNameRequest) -> SuggestNameResponse:
    not_implemented("M5")
