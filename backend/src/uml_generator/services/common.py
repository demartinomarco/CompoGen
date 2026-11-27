"""Helpers shared by the service apps.

Service modules must stay light: no torch, llama_cpp or sentence-transformers imports (PLAN §1.10).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, NoReturn

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from uml_generator.domains.capabilities import ModelCatalog, ModelsFileError, get_catalog
from uml_generator.domains.constraints import ConstraintViolationError
from uml_generator.domains.contracts.common import ErrorDetail, ServiceHealth
from uml_generator.env import load_project_env

SERVICE_VERSION = "0.1.0"

NOT_IMPLEMENTED: dict[int | str, dict[str, Any]] = {
    501: {"model": ErrorDetail, "description": "Placeholder: not implemented yet."},
}


def create_service_app(
    name: str,
    title: str,
    description: str,
    health_status: Callable[[], tuple[str, dict[str, Any] | None]] | None = None,
) -> FastAPI:
    """Create a FastAPI app with ``GET /health`` and the 422 handler for constraint violations.

    ``health_status`` returns ``(status, details)`` for ``/health`` (always HTTP 200); default ``ok``."""
    app = FastAPI(
        title=title,
        description=description,
        version=SERVICE_VERSION,
        separate_input_output_schemas=False,
    )

    @app.get("/health", response_model=ServiceHealth, tags=["health"])
    def health() -> ServiceHealth:
        if health_status is None:
            return ServiceHealth(service=name, version=SERVICE_VERSION)
        status, details = health_status()
        return ServiceHealth(status=status, service=name, version=SERVICE_VERSION, details=details)

    @app.exception_handler(ConstraintViolationError)
    async def _constraint_violation(_request: Any, exc: ConstraintViolationError) -> JSONResponse:
        return JSONResponse(status_code=422, content=exc.to_response().model_dump(mode="json"))

    @app.exception_handler(ModelsFileError)
    async def _models_file_error(_request: Any, exc: ModelsFileError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    return app


_ENV_LOADED = False


def get_model_catalog() -> ModelCatalog:
    """FastAPI dependency: the dynamic model catalog (endpoint discovery + ``models.json`` overlay, TTL
    cache; rebuilt when ``models.json`` changes). Loads the project ``.env`` on first use."""
    global _ENV_LOADED
    if not _ENV_LOADED:
        load_project_env()
        _ENV_LOADED = True
    return get_catalog()


def not_implemented(step: str) -> NoReturn:
    """Raise the 501 used by placeholder routes; ``step`` is the plan step that implements the route."""
    raise HTTPException(status_code=501, detail=f"Not implemented yet ({step}).")
