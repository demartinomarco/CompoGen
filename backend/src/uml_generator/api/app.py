from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter
from uml_generator.api.generation_service import GenerationService
from uml_generator.api.streaming import encode_stream_with_errors
from uml_generator.domains.models import ModelConfig, TaskType


model_config_adapter = TypeAdapter(ModelConfig)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    service = GenerationService.create_default()
    app.state.generation_service = service

    try:
        yield
    finally:
        service.close()


app = FastAPI(
    title="UML Generator API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health(request: Request) -> dict[str, Any]:
    service: GenerationService = request.app.state.generation_service

    return {
        "status": "ok",
        "registered_model_hosts": [host.value for host in service.registered_hosts()],
    }


@app.post("/v1/diagrams/generate")
def generate_diagram(
    body: dict[str, Any],
    request: Request,
) -> StreamingResponse:
    try:
        config = model_config_adapter.validate_python(body)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid ModelConfig: {exc}",
        ) from exc

    if config.task_type != TaskType.GENERATION:
        raise HTTPException(
            status_code=422,
            detail="Only task_type='generation' is supported by this endpoint.",
        )

    service: GenerationService = request.app.state.generation_service

    return StreamingResponse(
        encode_stream_with_errors(service.stream_generate(config)),
        media_type="application/x-ndjson",
    )
