"""Request handling of the search service: modes, filters, pagination, snippets, item details.

Configuration (environment):

- ``ELASTICSEARCH_URL``: use Elasticsearch; otherwise the in-memory backend.
- ``SEARCH_INDEX_PREFIX`` (default ``compogen``): index/alias name prefix.
- ``SEARCH_SNAPSHOT_PATH``: in-memory backend: load this JSON snapshot (written by the indexer with
  ``--backend memory --snapshot``, and by the startup build).
- ``SEARCH_AUTO_INDEX`` (default 1): check the index at startup and build it in the background if it is
  missing or stale (``autoindex.py``); ``SEARCH_INDEX_RETRY_SECONDS`` (default 600): retry interval of the
  full build after a lexical-only fallback or a failure.
- ``SEARCH_EMBEDDING_MODEL`` (default ``DEFAULT_EMBEDDING_MODEL`` or ``embeddinggemma-2``): model used
  when the service builds an index itself; queries always use the model recorded in the index.
- ``SEARCH_STRUCTURAL_{CANDIDATES,STEPS,TIMEOUT_S,WORKERS}``: see ``structural.py``.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from uml_generator.domains.contracts.search import (
    ItemDetail,
    ItemDiagram,
    QueryType,
    SearchHit,
    SearchHitKind,
    SearchMode,
    SearchPage,
    SearchRequest,
    SearchTarget,
)
from uml_generator.search.backend import (
    DEFAULT_INDEX_PREFIX,
    BackendHit,
    Filters,
    IndexInfo,
    IndexNotReadyError,
    SearchBackend,
)
from uml_generator.search.autoindex import IndexBuilder, auto_index_enabled, retry_seconds_from_env
from uml_generator.search.documents import DocKind, ParsedDiagram, try_parse_diagram
from uml_generator.search.embedding import SearchEmbedder, default_embedding_model, embedder_for_model
from uml_generator.search.structural import PairResult, StructuralReranker, StructuralSettings
from uml_generator.search.text import (
    HIGHLIGHT_POST,
    HIGHLIGHT_PRE,
    escape,
    split_identifier,
    tokenize,
    truncate,
)

logger = logging.getLogger(__name__)

MAX_NAMES_IN_SNIPPET = 6


class QueryError(ValueError):
    """Invalid query (HTTP 422), e.g. an unparsable diagram in structural mode."""


class EmbeddingUnavailableError(RuntimeError):
    """The embedding endpoint is not configured or failed (HTTP 503)."""


# --- snippets ------------------------------------------------------------------------------------


def _name_key(name: str) -> str:
    return split_identifier(name).lower()


def best_window_snippet(doc: dict[str, Any], query_vector: np.ndarray) -> str | None:
    """Semantic spec hits: the sentence window closest to the query vector."""
    windows = doc.get("windows") or []
    if not windows:
        return escape(truncate(doc.get("text", ""))) or None
    matrix = np.asarray([w["embedding"] for w in windows], dtype=np.float32)
    matrix /= np.clip(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12, None)
    best = int(np.argmax(matrix @ query_vector))
    return escape(truncate(windows[best]["text"]))


def names_snippet(doc: dict[str, Any], matched: dict[str, str | None]) -> str:
    """Diagram hits: matched element names first (marked), then the others.

    ``matched`` maps a hit element name to the query element it was matched to (shown as ``A ↔ B`` when the
    names differ) or None.
    """

    def render(names: Sequence[str], label: str) -> str | None:
        if not names:
            return None
        ordered = [n for n in names if n in matched] + [n for n in names if n not in matched]
        parts = []
        for name in ordered[:MAX_NAMES_IN_SNIPPET]:
            if name in matched:
                other = matched[name]
                text = f"{HIGHLIGHT_PRE}{escape(name)}{HIGHLIGHT_POST}"
                if other and _name_key(other) != _name_key(name):
                    text += f" ↔ {escape(other)}"
                parts.append(text)
            else:
                parts.append(escape(name))
        more = len(ordered) - MAX_NAMES_IN_SNIPPET
        return f"{label}: " + ", ".join(parts) + (f" (+{more} more)" if more > 0 else "")

    sections = [render(doc.get("components") or [], "Components"), render(doc.get("interfaces") or [], "Interfaces")]
    return " | ".join(s for s in sections if s)


def text_matches(doc: dict[str, Any], query: str, query_vector: np.ndarray | None, top: int = 3) -> dict[str, None]:
    """Diagram hits for a text query: elements sharing words with the query; if none, the ``top``
    elements whose (precomputed) name embedding is closest to the query vector."""
    terms = set(tokenize(query))
    names = (doc.get("components") or []) + (doc.get("interfaces") or [])
    matched = {n: None for n in names if terms & set(tokenize(split_identifier(n)))}
    if matched or query_vector is None:
        return matched
    graph = doc.get("graph") or {}
    vectors = graph.get("node_embeddings") or []
    if len(vectors) != len(graph.get("node_names", [])) or not vectors:
        return matched
    matrix = np.asarray(vectors, dtype=np.float32)
    matrix /= np.clip(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12, None)
    scores = matrix @ query_vector
    order = np.argsort(-scores)[:top]
    return {graph["node_names"][int(i)]: None for i in order}


def diagram_matches(doc: dict[str, Any], query: ParsedDiagram | None) -> dict[str, str | None]:
    """Diagram hits for a diagram query: elements with the same (normalised) name in the query."""
    if query is None:
        return {}
    keys = {_name_key(n): n for n in query.components + query.interfaces}
    names = (doc.get("components") or []) + (doc.get("interfaces") or [])
    return {n: keys[_name_key(n)] for n in names if _name_key(n) in keys}


class _GuardedEmbedder:
    """Turns embedding failures into ``EmbeddingUnavailableError`` (no endpoint details in messages)."""

    def __init__(self, inner: SearchEmbedder) -> None:
        self.inner = inner
        self.model_name = inner.model_name

    def embed_documents(self, texts, *, normalize: bool = True):
        try:
            return self.inner.embed_documents(texts, normalize=normalize)
        except Exception as exc:
            raise EmbeddingUnavailableError(f"Embedding request failed ({type(exc).__name__}).") from exc

    def embed_query(self, text):
        try:
            return self.inner.embed_query(text)
        except Exception as exc:
            raise EmbeddingUnavailableError(f"Embedding request failed ({type(exc).__name__}).") from exc


# --- service -------------------------------------------------------------------------------------


class SearchService:
    def __init__(
        self,
        backend: SearchBackend,
        *,
        embedder_factory: Callable[[str], SearchEmbedder] = embedder_for_model,
        structural: StructuralReranker | None = None,
        indexer: IndexBuilder | None = None,
    ) -> None:
        self.backend = backend
        self._embedder_factory = embedder_factory
        self._embedders: dict[str, SearchEmbedder] = {}
        self.structural = structural or StructuralReranker(StructuralSettings.from_env())
        self.indexer = indexer
        """Background index builder (started at service startup); None = no automatic build."""

    # helpers --------------------------------------------------------------------------------------

    def info(self) -> IndexInfo:
        info = self.backend.current()
        if info is None:
            if self.indexer is not None and self.indexer.building:
                raise IndexNotReadyError("The search index is being built; retry in a moment (see /health).")
            if self.indexer is not None and self.indexer.message:
                raise IndexNotReadyError(f"The search index is not available: {self.indexer.message}")
            raise IndexNotReadyError(
                "The search index has not been built (python -m uml_generator.tools.build_search_index)."
            )
        return info

    def health(self) -> tuple[str, dict[str, Any]]:
        """``/health`` status (``ok``, ``indexing``, ``lexical-only``, ``error``, ``no-index``) and details.

        Always served with HTTP 200 so containers stay healthy while the index is being built."""
        if self.indexer is not None and self.indexer.state != "idle":
            state, details = self.indexer.state, self.indexer.status()
        else:
            try:
                info = self.backend.current()
            except Exception:  # noqa: BLE001 - backend unreachable
                info = None
            state = "missing" if info is None else "lexical" if info.lexical_only else "ready"
            details = {"index_version": info.version if info else None,
                       "lexical_only": bool(info.lexical_only) if info else None}
        status = {"ready": "ok", "indexing": "indexing", "lexical": "lexical-only", "error": "error",
                  "missing": "no-index"}[state]
        return status, details

    def _require_embeddings(self, info: IndexInfo) -> None:
        if info.lexical_only:
            raise EmbeddingUnavailableError(
                "Embeddings unavailable: the index was built lexical-only (the embedding endpoint was "
                "unreachable). Lexical search works; semantic and structural search return after the full "
                "build succeeds (retried periodically)."
            )

    def embedder(self, info: IndexInfo) -> SearchEmbedder:
        model = info.embedding_model
        if model not in self._embedders:
            try:
                self._embedders[model] = self._embedder_factory(model)
            except ValueError as exc:  # e.g. LLAMA_CPP_BASE_URL not set (message has no secrets)
                raise EmbeddingUnavailableError(f"Embedding model {model!r} is not available: {exc}") from exc
            except Exception as exc:
                raise EmbeddingUnavailableError(
                    f"Embedding model {model!r} is not available ({type(exc).__name__})."
                ) from exc
        return self._embedders[model]

    def _embed(self, info: IndexInfo, text: str, *, as_query: bool) -> np.ndarray:
        self._require_embeddings(info)
        embedder = self.embedder(info)
        try:
            vector = embedder.embed_query(text) if as_query else embedder.embed_documents([text])[0]
        except Exception as exc:
            raise EmbeddingUnavailableError(f"Embedding request failed ({type(exc).__name__}).") from exc
        return np.asarray(vector, dtype=np.float32)

    @staticmethod
    def _hit(kind: DocKind, hit: BackendHit, score: float, snippet: str | None) -> SearchHit:
        doc = hit.doc
        if kind == DocKind.SPECS:
            return SearchHit(
                id=doc["id"], item_id=doc["item_id"], dataset=doc["dataset"], kind=SearchHitKind.SPECIFICATION,
                title=doc["title"], score=score, snippet=snippet, alternatives=list(doc.get("alternatives") or []),
                source=doc.get("source", "dataset"),
            )
        style = doc.get("architectural_style")
        title = f"{doc['title']} — {style}" if style else f"{doc['title']} ({doc['diagram_id']})"
        return SearchHit(
            id=doc["id"], item_id=doc["item_id"], dataset=doc["dataset"], kind=SearchHitKind.DIAGRAM,
            title=title, score=score, snippet=snippet, alternatives=list(doc.get("alternatives") or []),
            diagram_id=doc["diagram_id"], source=doc.get("source", "dataset"),
        )

    # search ---------------------------------------------------------------------------------------

    def search(self, request: SearchRequest) -> SearchPage:
        info = self.info()
        filters = Filters(datasets=request.datasets, exclude_item_ids=tuple(request.exclude_item_ids))
        offset = (request.page - 1) * request.page_size
        size = request.page_size
        mode = request.mode
        target, query_type = request.target, request.query_type
        snippets = request.with_snippets
        warnings: list[str] = []
        hits: list[SearchHit]

        if target == SearchTarget.SPECIFICATIONS:
            if mode == SearchMode.LEXICAL:
                result = self.backend.lexical(
                    DocKind.SPECS, request.query, filters, offset=offset, size=size, highlight=snippets
                )
                hits = [
                    self._hit(DocKind.SPECS, h, h.score,
                              (h.highlight or escape(truncate(h.doc.get("text", "")))) if snippets else None)
                    for h in result.hits
                ]
            else:
                vector = self._embed(info, request.query, as_query=query_type == QueryType.TEXT)
                result = self.backend.vector(DocKind.SPECS, vector, filters, offset=offset, size=size)
                hits = [
                    self._hit(DocKind.SPECS, h, h.score, best_window_snippet(h.doc, vector) if snippets else None)
                    for h in result.hits
                ]
            total = result.total
        elif query_type == QueryType.TEXT:
            vector = self._embed(info, request.query, as_query=True)
            result = self.backend.vector(DocKind.DIAGRAMS, vector, filters, offset=offset, size=size)
            hits = [
                self._hit(DocKind.DIAGRAMS, h, h.score,
                          names_snippet(h.doc, text_matches(h.doc, request.query, vector)) if snippets else None)
                for h in result.hits
            ]
            total = result.total
        else:
            parsed = try_parse_diagram(request.query)
            if mode == SearchMode.STRUCTURAL and parsed is None:
                raise QueryError("Structural search needs a parsable PlantUML component diagram as the query.")
            vector = self._embed(info, request.query, as_query=False)
            if mode == SearchMode.SEMANTIC:
                result = self.backend.vector(DocKind.DIAGRAMS, vector, filters, offset=offset, size=size)
                hits = [
                    self._hit(DocKind.DIAGRAMS, h, h.score,
                              names_snippet(h.doc, diagram_matches(h.doc, parsed)) if snippets else None)
                    for h in result.hits
                ]
                total = result.total
            else:
                hits, total, warnings = self._structural(info, parsed, vector, filters, offset, size, snippets)

        return SearchPage(
            target=target, query_type=query_type, mode=mode, hits=hits, total=total, page=request.page,
            page_size=size, index_version=info.version, embedding_model=info.embedding_model, warnings=warnings,
        )

    def _structural(
        self, info: IndexInfo, parsed: ParsedDiagram, vector: np.ndarray, filters: Filters,
        offset: int, size: int, snippets: bool,
    ) -> tuple[list[SearchHit], int, list[str]]:
        candidates = self.backend.vector(
            DocKind.DIAGRAMS, vector, filters, offset=0, size=self.structural.settings.candidates
        ).hits
        results, warnings = self.structural.rerank(
            parsed.graph_json, [c.doc for c in candidates], _GuardedEmbedder(self.embedder(info)),
            index_version=info.version,
        )

        def key(item: tuple[int, BackendHit]) -> tuple:
            position, hit = item
            result = results.get(hit.doc["id"])
            if result is None:
                return (1, position)
            return (0, -(result.score or 0.0), -hit.score, position)

        ordered = [hit for _, hit in sorted(enumerate(candidates), key=key)]
        hits = []
        for hit in ordered[offset : offset + size]:
            result: PairResult | None = results.get(hit.doc["id"])
            snippet = None
            if snippets:
                matched = dict(result.alignment) if result is not None else diagram_matches(hit.doc, parsed)
                snippet = names_snippet(hit.doc, matched)
            hits.append(self._hit(DocKind.DIAGRAMS, hit, (result.score or 0.0) if result else 0.0, snippet))
        return hits, len(candidates), warnings

    # items ----------------------------------------------------------------------------------------

    def item(self, item_id: str) -> ItemDetail | None:
        self.info()
        filters = Filters(item_ids=(item_id,), sources=())
        specs = self.backend.find(DocKind.SPECS, filters, limit=1)
        if not specs:
            return None
        spec = specs[0]
        diagrams = sorted(self.backend.find(DocKind.DIAGRAMS, filters), key=lambda d: (d["index"], d["diagram_id"]))
        return ItemDetail(
            item_id=spec["item_id"], dataset=spec["dataset"], title=spec["title"], specification=spec["text"],
            diagrams=[ItemDiagram(diagram_id=d["diagram_id"], content=d["puml"]) for d in diagrams],
        )


# --- construction from the environment ------------------------------------------------------------


def backend_from_env() -> SearchBackend:
    prefix = os.environ.get("SEARCH_INDEX_PREFIX") or DEFAULT_INDEX_PREFIX
    url = os.environ.get("ELASTICSEARCH_URL")
    if url:
        from uml_generator.search.es_backend import ElasticsearchBackend

        return ElasticsearchBackend.from_url(url, prefix=prefix)
    from uml_generator.search.memory_backend import InMemoryBackend

    backend = InMemoryBackend(prefix=prefix)
    snapshot = os.environ.get("SEARCH_SNAPSHOT_PATH")
    if snapshot and Path(snapshot).is_file():
        backend.load_snapshot(Path(snapshot))
    return backend


def service_from_env() -> SearchService:
    """The service from the environment; with ``SEARCH_AUTO_INDEX`` (default on) it gets an
    ``IndexBuilder``, started by the app's startup hook (``start_indexing``)."""
    backend = backend_from_env()
    indexer = None
    if auto_index_enabled():
        snapshot = os.environ.get("SEARCH_SNAPSHOT_PATH")
        indexer = IndexBuilder(
            backend, embedder_for_model, default_embedding_model(), retry_seconds=retry_seconds_from_env(),
            snapshot=Path(snapshot) if snapshot and backend.name == "memory" else None,
        )
    return SearchService(backend, indexer=indexer)
