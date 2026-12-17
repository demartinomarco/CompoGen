"""Search service (PLAN §3.1, M2): specification/diagram search (lexical, semantic, structural,
cross-modal) over the public datasets, and item details.

Backends: Elasticsearch when ``ELASTICSEARCH_URL`` is set, otherwise the in-memory backend (snapshot from
``SEARCH_SNAPSHOT_PATH``). At startup the index is checked against the current dataset version, embedding
model and schema and, if missing or stale, built in a background thread (``search/autoindex.py``;
``SEARCH_AUTO_INDEX=0`` disables it); ``GET /health`` reports the build state (always HTTP 200). See
``docs/m2_search.md``.

Errors: 422 invalid mode or unparsable query diagram (structural), 404 unknown item, 503 index not built
yet / being built, Elasticsearch unreachable or embeddings unavailable (lexical-only index).

Run: ``uvicorn uml_generator.services.search.app:app``.
"""
from __future__ import annotations

import threading
from typing import Annotated, Any, Callable

from fastapi import Depends, HTTPException

from uml_generator.domains.contracts.common import ErrorDetail
from uml_generator.domains.contracts.search import (
    SEARCH_MODES,
    ItemDetail,
    QueryType,
    SearchPage,
    SearchQuery,
    SearchRequest,
    SearchTarget,
    allowed_modes,
    default_mode,
    search_path,
)
from uml_generator.env import load_project_env
from uml_generator.search.backend import IndexNotReadyError
from uml_generator.search.service import EmbeddingUnavailableError, QueryError, SearchService, service_from_env
from uml_generator.services.common import create_service_app

def _current_service() -> SearchService:
    """The service, honouring ``app.dependency_overrides`` (tests)."""
    return app.dependency_overrides.get(get_search_service, get_search_service)()


def _health() -> tuple[str, dict[str, Any] | None]:
    return _current_service().health()


app = create_service_app(
    "search",
    title="CompoGen search service",
    description="Search over dataset specifications and base diagrams (Elasticsearch + graph re-ranking).",
    health_status=_health,
)

ERRORS: dict[int | str, dict[str, Any]] = {
    503: {"model": ErrorDetail, "description": "Index not built, or Elasticsearch / embeddings unavailable."},
}

_service: SearchService | None = None
_service_lock = threading.Lock()


def get_search_service() -> SearchService:
    """FastAPI dependency: the process-wide ``SearchService`` (built from the environment on first use;
    tests override it with ``app.dependency_overrides``)."""
    global _service
    with _service_lock:
        if _service is None:
            load_project_env()
            _service = service_from_env()
        return _service


def set_search_service(service: SearchService | None) -> None:
    global _service
    with _service_lock:
        _service = service


def _start_indexing() -> None:
    """Startup hook: check the index and build it in the background if missing or stale."""
    service = _current_service()
    if service.indexer is not None:
        service.indexer.start()


def _close_structural_pool() -> None:
    """Shutdown hook: stop the index builder and the structural re-rank worker processes (spawned lazily)."""
    with _service_lock:
        if _service is not None:
            if _service.indexer is not None:
                _service.indexer.stop(timeout=1.0)
            _service.structural.close()


app.add_event_handler("startup", _start_indexing)
app.add_event_handler("shutdown", _close_structural_pool)


ServiceDep = Annotated[SearchService, Depends(get_search_service)]


def to_search_request(target: SearchTarget, query_type: QueryType, body: SearchQuery) -> SearchRequest:
    """Turn a per-combination body into a ``SearchRequest`` (422 if the mode is not allowed)."""
    try:
        return SearchRequest(target=target, query_type=query_type, **body.model_dump())
    except ValueError as exc:
        modes = [m.value for m in allowed_modes(target, query_type)]
        raise HTTPException(status_code=422, detail=f"Invalid mode; allowed: {modes}.") from exc


def run_search(service: SearchService, request: SearchRequest) -> SearchPage:
    try:
        return service.search(request)
    except QueryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (IndexNotReadyError, EmbeddingUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _make_route(target: SearchTarget, query_type: QueryType) -> Callable[..., SearchPage]:
    def route(body: SearchQuery, service: ServiceDep) -> SearchPage:
        return run_search(service, to_search_request(target, query_type, body))

    route.__name__ = f"search_{target.value}_from_{query_type.value}"
    return route


for (_target, _query_type), _modes in SEARCH_MODES.items():
    app.post(
        search_path(_target, _query_type),
        response_model=SearchPage,
        responses=ERRORS,
        tags=["search"],
        summary=f"Search {_target.value} from {_query_type.value}",
        description=f"Modes: {', '.join(m.value for m in _modes)} "
        f"(default {default_mode(_target, _query_type).value}). Pages of `page_size` (default 10) hits; "
        "`datasets` (default all) and `exclude_item_ids` filter the results.",
    )(_make_route(_target, _query_type))


@app.post(
    "/v1/search",
    response_model=SearchPage,
    responses=ERRORS,
    tags=["search"],
    summary="Generic search (target and query type in the body)",
)
def search(body: SearchRequest, service: ServiceDep) -> SearchPage:
    return run_search(service, body)


@app.get(
    "/v1/items/{item_id}",
    response_model=ItemDetail,
    responses={**ERRORS, 404: {"model": ErrorDetail, "description": "Unknown item."}},
    tags=["items"],
    summary="Specification and all base diagram alternatives of an item",
)
def item_detail(item_id: str, service: ServiceDep) -> ItemDetail:
    try:
        detail = service.item(item_id)
    except (IndexNotReadyError, EmbeddingUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown item {item_id!r}.")
    return detail
