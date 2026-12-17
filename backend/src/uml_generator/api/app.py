from __future__ import annotations

"""Module providing the FastAPI application and endpoints for the UML Generator API.

This module defines the API surface for generating UML diagrams, checking system health,
and retrieving available models and dataset items.
"""

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import TypeAdapter
from uml_generator.api.catalog import dataset_item_summaries, load_available_models
from uml_generator.api.generation_service import GenerationService
from uml_generator.api.streaming import encode_stream_with_errors
from uml_generator.domains.capabilities import ModelsFileError
from uml_generator.domains.capability_probe import start_background_probe
from uml_generator.domains.models import ModelConfig, TaskType
from uml_generator.storage.dataset_store import get_dataset_store

logger = logging.getLogger(__name__)

model_config_adapter = TypeAdapter(ModelConfig)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage the lifecycle of the FastAPI application.

    Initializes the GenerationService and attaches it to the application state,
    ensuring that resources are properly cleaned up upon shutdown.

    Args:
        app: The FastAPI application instance.

    Yields:
        None.
    """
    service = GenerationService.create_default()
    app.state.generation_service = service

    # Opt-in capability probe (COMPOGEN_MODEL_PROBE): verifies models whose information is missing
    # against the live endpoint and writes the results back to models.json. A daemon thread does the
    # work; it never blocks or breaks startup.
    try:
        start_background_probe()
    except Exception:  # noqa: BLE001 - probing is best-effort, the API must come up regardless
        logger.exception("Could not start the model capability probe.")

    try:
        yield
    finally:
        service.close()


app = FastAPI(
    title="UML Generator API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(ModelsFileError)
async def models_file_error(_request: Request, exc: ModelsFileError) -> JSONResponse:
    """A missing or invalid models.json is a configuration error, reported as 503 with its reason."""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/health")
def health(request: Request) -> dict[str, Any]:
    """Check the health status of the API and its registered model hosts.

    Args:
        request: The incoming HTTP request.

    Returns:
        A dictionary containing the status and a list of registered model hosts.
    """
    service: GenerationService = request.app.state.generation_service

    return {
        "status": "ok",
        "registered_model_hosts": [host.value for host in service.registered_hosts()],
    }


@app.get("/v1/models")
def available_models() -> list[dict[str, Any]]:
    """Retrieve the generation models of the dynamic catalog (PLAN §3.6).

    Returns:
        A list of dictionaries, each describing a model with its capability flags, `available`
        (served right now) and `unverified` (capabilities not tested against the endpoint).
    """
    return load_available_models()


@app.get("/v1/dataset-items")
def dataset_items() -> list[dict[str, Any]]:
    """Retrieve summaries of available dataset items.

    Returns:
        A list of dictionaries containing summaries of dataset items.
    """
    return dataset_item_summaries(get_dataset_store())


@app.post("/v1/diagrams/generate")
def generate_diagram(
    body: dict[str, Any],
    request: Request,
) -> StreamingResponse:
    """Generate a UML diagram based on the provided configuration.

    This endpoint validates the input configuration and streams the generated 
    diagram data back to the client in NDJSON format.

    Args:
        body: The configuration for the diagram generation, expected to map to ModelConfig.
        request: The incoming HTTP request.

    Returns:
        A StreamingResponse containing the generated diagram data.

    Raises:
        HTTPException: If the input configuration is invalid (422) or if the 
            task_type is not 'generation' (422).
    """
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
