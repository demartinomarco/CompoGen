"""The ``SearchBackend`` interface shared by the Elasticsearch and in-memory implementations.

Index lifecycle (versioned indices + alias):

1. ``create_version(info, specs, diagrams)`` writes the documents into new indices named
   ``<prefix>-specs-<version>`` / ``<prefix>-diagrams-<version>``;
2. ``activate(version)`` points the aliases ``<prefix>-specs`` / ``<prefix>-diagrams`` at them
   (atomically in Elasticsearch) and optionally drops older versions;
3. queries always go through the aliases; ``current()`` returns the active ``IndexInfo``, whose
   ``version`` is reported in every ``SearchPage`` (``index_version``).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol, runtime_checkable

from uml_generator.search.documents import BASE_TAG, SOURCE_DATASET, DocKind

SCHEMA_VERSION = 1
DEFAULT_INDEX_PREFIX = "compogen"


class IndexNotReadyError(RuntimeError):
    """No active index (the indexer has not been run, or the backend is unreachable)."""


@dataclass(frozen=True)
class IndexInfo:
    version: str
    embedding_model: str
    dims: int
    schema_version: int = SCHEMA_VERSION
    built_at: str = ""
    fingerprint: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    lexical_only: bool = False
    """Built without embeddings (embedding endpoint unreachable): only the lexical modes work."""
    dataset_version: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IndexInfo":
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)


@dataclass(frozen=True)
class Filters:
    """Document filters. ``tags`` only applies to diagrams; ``sources`` defaults to the datasets."""

    datasets: Sequence[str] | None = None
    exclude_item_ids: Sequence[str] = ()
    item_ids: Sequence[str] | None = None
    sources: Sequence[str] = (SOURCE_DATASET,)
    tags: Sequence[str] = (BASE_TAG,)

    def matches(self, kind: DocKind, doc: dict[str, Any]) -> bool:
        if self.datasets is not None and doc.get("dataset") not in self.datasets:
            return False
        if doc.get("item_id") in self.exclude_item_ids:
            return False
        if self.item_ids is not None and doc.get("item_id") not in self.item_ids:
            return False
        if self.sources and doc.get("source", SOURCE_DATASET) not in self.sources:
            return False
        if kind == DocKind.DIAGRAMS and self.tags and doc.get("tag") not in self.tags:
            return False
        return True


@dataclass
class BackendHit:
    doc: dict[str, Any]
    score: float
    highlight: str | None = None


@dataclass
class ResultSet:
    total: int
    hits: list[BackendHit]


@runtime_checkable
class SearchBackend(Protocol):
    name: str

    def current(self) -> IndexInfo | None:
        """The active index (via the alias), or None."""
        ...

    def has_version(self, version: str) -> bool:
        ...

    def create_version(self, info: IndexInfo, specs: list[dict[str, Any]], diagrams: list[dict[str, Any]]) -> None:
        """Creates (or re-creates) the versioned indices and loads the documents."""
        ...

    def activate(self, version: str, *, drop_old: bool = True) -> None:
        ...

    def lexical(
        self, kind: DocKind, query: str, filters: Filters, *, offset: int, size: int, highlight: bool
    ) -> ResultSet:
        """BM25 over the text fields; ``highlight`` adds an HTML-safe snippet with ``<mark>`` tags."""
        ...

    def vector(self, kind: DocKind, vector: Sequence[float], filters: Filters, *, offset: int, size: int) -> ResultSet:
        """Exact cosine kNN over the ``embedding`` field (score = cosine similarity)."""
        ...

    def find(self, kind: DocKind, filters: Filters, *, limit: int = 1000) -> list[dict[str, Any]]:
        """Documents matching the filters (no ranking), sorted by id."""
        ...
