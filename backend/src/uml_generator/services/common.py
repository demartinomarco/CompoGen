"""Helpers shared by the service apps.

Service modules must stay light: no torch, llama_cpp or sentence-transformers imports (PLAN §1.10).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any, NoReturn

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from uml_generator.domains.capabilities import ModelCatalog, default_models_path, load_model_catalog
from uml_generator.domains.constraints import ConstraintViolationError
from uml_generator.domains.contracts.common import ErrorDetail, ServiceHealth

SERVICE_VERSION = "0.1.0"

NOT_IMPLEMENTED: dict[int | str, dict[str, Any]] = {
    501: {"model": ErrorDetail, "description": "Placeholder: not implemented yet."},
}


def create_service_app(name: str, title: str, description: str) -> FastAPI:
    """Create a FastAPI app with ``GET /health`` and the 422 handler for constraint violations."""
    app = FastAPI(
        title=title,
        description=description,
        version=SERVICE_VERSION,
        separate_input_output_schemas=False,
    )

    @app.get("/health", response_model=ServiceHealth, tags=["health"])
    def health() -> ServiceHealth:
        return ServiceHealth(service=name, version=SERVICE_VERSION)

    @app.exception_handler(ConstraintViolationError)
    async def _constraint_violation(_request: Any, exc: ConstraintViolationError) -> JSONResponse:
        return JSONResponse(status_code=422, content=exc.to_response().model_dump(mode="json"))

    return app


@lru_cache(maxsize=4)
def _cached_catalog(path: str, mtime_ns: int) -> ModelCatalog:
    return load_model_catalog(path)


def get_model_catalog() -> ModelCatalog:
    """FastAPI dependency: the model catalog, reloaded when ``models.json`` changes."""
    path = default_models_path()
    return _cached_catalog(str(path), path.stat().st_mtime_ns)


def not_implemented(step: str) -> NoReturn:
    """Raise the 501 used by placeholder routes; ``step`` is the plan step that implements the route."""
    raise HTTPException(status_code=501, detail=f"Not implemented yet ({step}).")
