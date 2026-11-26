"""Search service (PLAN §3.1, M2): specification/diagram search (lexical, semantic, structural,
cross-modal) and item details.

Skeleton: ``/health`` plus typed placeholders. Mode checks against ``SEARCH_MODES`` are already done
(422) before the 501.

Run: ``uvicorn uml_generator.services.search.app:app``.
"""
from __future__ import annotations

from typing import Callable

from fastapi import HTTPException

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
from uml_generator.services.common import NOT_IMPLEMENTED, create_service_app, not_implemented

app = create_service_app(
    "search",
    title="CompoGen search service",
    description="Search over dataset specifications and base diagrams (Elasticsearch + graph re-ranking).",
)


def to_search_request(target: SearchTarget, query_type: QueryType, body: SearchQuery) -> SearchRequest:
    """Turn a per-combination body into a ``SearchRequest`` (422 if the mode is not allowed)."""
    try:
        return SearchRequest(target=target, query_type=query_type, **body.model_dump())
    except ValueError as exc:
        modes = [m.value for m in allowed_modes(target, query_type)]
        raise HTTPException(status_code=422, detail=f"Invalid mode; allowed: {modes}.") from exc


def _make_route(target: SearchTarget, query_type: QueryType) -> Callable[[SearchQuery], SearchPage]:
    def route(body: SearchQuery) -> SearchPage:
        to_search_request(target, query_type, body)
        not_implemented("M2")

    route.__name__ = f"search_{target.value}_from_{query_type.value}"
    return route


for (_target, _query_type), _modes in SEARCH_MODES.items():
    app.post(
        search_path(_target, _query_type),
        response_model=SearchPage,
        responses=NOT_IMPLEMENTED,
        tags=["search"],
        summary=f"Search {_target.value} from {_query_type.value}",
        description=f"Modes: {', '.join(m.value for m in _modes)} "
        f"(default {default_mode(_target, _query_type).value}).",
    )(_make_route(_target, _query_type))


@app.post(
    "/v1/search",
    response_model=SearchPage,
    responses=NOT_IMPLEMENTED,
    tags=["search"],
    summary="Generic search (target and query type in the body)",
)
def search(body: SearchRequest) -> SearchPage:
    not_implemented("M2")


@app.get(
    "/v1/items/{item_id}",
    response_model=ItemDetail,
    responses=NOT_IMPLEMENTED,
    tags=["items"],
    summary="Specification and all base diagram alternatives of an item",
)
def item_detail(item_id: str) -> ItemDetail:
    not_implemented("M2")
