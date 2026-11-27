"""Search contracts (PLAN M2, M6c).

Allowed (target, query type) combinations and their modes::

    specifications from text     lexical (default) | semantic
    specifications from diagram  semantic (cross-modal)
    diagrams from diagram        semantic (default) | structural
    diagrams from text           semantic (cross-modal)
"""
from __future__ import annotations

from enum import Enum

from pydantic import Field, model_validator

from uml_generator.domains.contracts.common import ContractModel

SEARCH_PAGE_SIZE = 10


class SearchTarget(str, Enum):
    SPECIFICATIONS = "specifications"
    DIAGRAMS = "diagrams"


class QueryType(str, Enum):
    TEXT = "text"
    DIAGRAM = "diagram"


class SearchMode(str, Enum):
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    STRUCTURAL = "structural"


SEARCH_MODES: dict[tuple[SearchTarget, QueryType], tuple[SearchMode, ...]] = {
    (SearchTarget.SPECIFICATIONS, QueryType.TEXT): (SearchMode.LEXICAL, SearchMode.SEMANTIC),
    (SearchTarget.SPECIFICATIONS, QueryType.DIAGRAM): (SearchMode.SEMANTIC,),
    (SearchTarget.DIAGRAMS, QueryType.DIAGRAM): (SearchMode.SEMANTIC, SearchMode.STRUCTURAL),
    (SearchTarget.DIAGRAMS, QueryType.TEXT): (SearchMode.SEMANTIC,),
}
"""Allowed modes per (target, query type). The first one is the default."""


def allowed_modes(target: SearchTarget, query_type: QueryType) -> tuple[SearchMode, ...]:
    return SEARCH_MODES[(target, query_type)]


def default_mode(target: SearchTarget, query_type: QueryType) -> SearchMode:
    return SEARCH_MODES[(target, query_type)][0]


def search_path(target: SearchTarget, query_type: QueryType) -> str:
    """Service route for a combination, e.g. ``/v1/search/specifications/from-text``."""
    return f"/v1/search/{target.value}/from-{query_type.value}"


class SearchQuery(ContractModel):
    """Body of the per-combination search routes (target and query type come from the path)."""

    query: str = Field(min_length=1, description="Query text or PlantUML diagram.")
    mode: SearchMode | None = Field(default=None, description="None = default mode for the combination.")
    datasets: list[str] | None = Field(default=None, description="None = all datasets.")
    exclude_item_ids: list[str] = Field(default_factory=list)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=SEARCH_PAGE_SIZE, ge=1, le=50)
    with_snippets: bool = True


class SearchRequest(SearchQuery):
    """Generic search body (used by the gateway and the MCP adapter)."""

    target: SearchTarget
    query_type: QueryType

    @model_validator(mode="after")
    def _check_mode(self) -> "SearchRequest":
        modes = allowed_modes(self.target, self.query_type)
        if self.mode is None:
            self.mode = modes[0]
        elif self.mode not in modes:
            raise ValueError(
                f"Mode {self.mode.value!r} is not available for {self.target.value} from "
                f"{self.query_type.value}; allowed: {[m.value for m in modes]}."
            )
        return self


class SearchHitKind(str, Enum):
    SPECIFICATION = "specification"
    DIAGRAM = "diagram"


class SearchHit(ContractModel):
    id: str = Field(description="Hit id: the item id for specifications, `<item_id>/<diagram_id>` for diagrams.")
    item_id: str
    dataset: str
    kind: SearchHitKind
    title: str
    score: float
    snippet: str | None = Field(
        default=None,
        description="HTML-safe snippet: escaped text, matches wrapped in `<mark>` tags.",
    )
    diagram_id: str | None = Field(default=None, description="Diagram hits: the diagram id (`v<N>_base`).")
    source: str = Field(default="dataset", description="`dataset` (public datasets); `user` is reserved.")
    alternatives: list[str] = Field(
        default_factory=list, description="Diagram ids of the item's base alternatives."
    )


class SearchPage(ContractModel):
    target: SearchTarget
    query_type: QueryType
    mode: SearchMode
    hits: list[SearchHit]
    total: int
    page: int
    page_size: int
    index_version: str | None = None
    embedding_model: str | None = Field(default=None, description="Embedding model of the index.")
    warnings: list[str] = Field(default_factory=list)


class ItemDiagram(ContractModel):
    diagram_id: str
    content: str


class ItemDetail(ContractModel):
    """Response of ``GET /v1/items/{item_id}`` (spec + all base diagram alternatives)."""

    item_id: str
    dataset: str
    title: str
    specification: str
    diagrams: list[ItemDiagram]


class SearchModesRule(ContractModel):
    target: SearchTarget
    query_type: QueryType
    modes: list[SearchMode]
    default: SearchMode


def search_modes_rules() -> list[SearchModesRule]:
    return [
        SearchModesRule(target=t, query_type=q, modes=list(m), default=m[0])
        for (t, q), m in SEARCH_MODES.items()
    ]
