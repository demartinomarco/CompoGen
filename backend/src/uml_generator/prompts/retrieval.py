"""Example retrieval for prompting (PLAN M1: RAG and similarity-based few-shot selection).

``ExampleRetriever`` is the seam between prompt construction and search:

- ``InProcessExampleRetriever``: BM25 (lexical) and remote embeddings (semantic) over the dataset
  specifications, computed in the process. Used by the CLI and by the generation service when no search
  service is configured.
- ``HttpExampleRetriever``: the M2 search service (``SEARCH_SERVICE_URL``), through the M0 search
  contract (``POST /v1/search/{target}/from-text`` + ``GET /v1/items/{item_id}``). This is the only HTTP
  search client; ``uml_generator.search.client`` re-exports it.

``get_example_retriever()`` picks one from the environment.

Only ``base`` diagrams are ever returned (never the ``rename``/``shuffle`` calibration variants). Items in
``exclude_item_ids`` are never returned (leak filter, PLAN §2.4).
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from uml_generator.prompts.text_index import BM25Index

logger = logging.getLogger(__name__)

RetrievalMode = Literal["lexical", "semantic"]
RetrievalTarget = Literal["spec", "diagram"]

SEARCH_SERVICE_URL_VARIABLE = "SEARCH_SERVICE_URL"
RETRIEVAL_EMBEDDING_MODEL_VARIABLE = "RETRIEVAL_EMBEDDING_MODEL"

BASE_TAG = "base"


@dataclass(frozen=True)
class RetrievedExample:
    """One retrieved dataset example: an item's specification and one of its base diagrams.

    Attributes:
        item_id: Dataset item id (``<dataset>_<item>``, ``DatasetItem.make_item_id``).
        diagram_id: Diagram id within the item (``v<N>_base``).
        score: Retrieval score (BM25 for lexical, cosine similarity for semantic). Higher is better.
        specification: The item's specification text.
        diagram: The PlantUML content of the base diagram.
    """

    item_id: str
    diagram_id: str
    score: float
    specification: str
    diagram: str


@runtime_checkable
class ExampleRetriever(Protocol):
    """Retrieves dataset examples similar to a query specification.

    Implementations must:
    - return at most ``k`` examples, best first, one per dataset item;
    - only return items of ``datasets`` (``None`` = all datasets);
    - never return an item in ``exclude_item_ids``;
    - only return ``base`` diagrams.

    ``target`` selects what the query is matched against: the item specifications (default) or its base
    diagrams (``RagConfig.target``).
    """

    def retrieve(
        self,
        query_text: str,
        *,
        k: int,
        mode: RetrievalMode,
        datasets: list[str] | None = None,
        exclude_item_ids: set[str] | frozenset[str] = frozenset(),
        target: RetrievalTarget = "spec",
    ) -> list[RetrievedExample]:
        ...


@dataclass(frozen=True)
class CorpusEntry:
    """An item of the retrieval corpus (with its first base diagram)."""

    item_id: str
    dataset: str
    diagram_id: str
    specification: str
    diagram: str


def dataset_corpus(dataset_store: Mapping[str, Any] | None = None) -> list[CorpusEntry]:
    """The retrieval corpus: every dataset item with a base diagram, with its lowest-version base diagram.

    SE II items have two expert base diagrams; retrieval deterministically uses the first one (``v0_base``)
    so the same query always yields the same prompt.
    """
    if dataset_store is None:
        from uml_generator.storage.dataset_store import get_dataset_store

        dataset_store = get_dataset_store()
    entries: list[CorpusEntry] = []
    for item in dataset_store.values():
        base = sorted(
            (diagram for diagram in item.diagrams if diagram.tag == BASE_TAG),
            key=lambda diagram: diagram.version,
        )
        if not base:
            continue
        entries.append(
            CorpusEntry(
                item_id=item.make_item_id(),
                dataset=item.dataset_name,
                diagram_id=base[0].make_diagram_id(),
                specification=item.specification_text,
                diagram=base[0].content,
            )
        )
    entries.sort(key=lambda entry: entry.item_id)
    return entries


def _rank(
    entries: list[CorpusEntry],
    scores: Iterable[float],
    *,
    k: int,
    datasets: list[str] | None,
    exclude_item_ids: set[str] | frozenset[str],
) -> list[RetrievedExample]:
    allowed = set(datasets) if datasets is not None else None
    ranked = sorted(
        (
            (score, entry)
            for score, entry in zip(scores, entries)
            if entry.item_id not in exclude_item_ids
            and (allowed is None or entry.dataset in allowed)
        ),
        key=lambda pair: (-pair[0], pair[1].item_id),
    )
    return [
        RetrievedExample(
            item_id=entry.item_id,
            diagram_id=entry.diagram_id,
            score=float(score),
            specification=entry.specification,
            diagram=entry.diagram,
        )
        for score, entry in ranked[: max(0, k)]
    ]


EmbedderFactory = Callable[[str], Any]


def _default_embedder_factory(model_name: str) -> Any:
    from uml_generator.inference.clients.remote_embedding_client import RemoteEmbeddingClient

    return RemoteEmbeddingClient.from_env(model_name)


def default_retrieval_embedding_model() -> str | None:
    """Embedding model for semantic retrieval: ``RETRIEVAL_EMBEDDING_MODEL``, else the catalog default."""
    configured = os.environ.get(RETRIEVAL_EMBEDDING_MODEL_VARIABLE)
    if configured:
        return configured
    try:
        from uml_generator.domains.capabilities import ModelRole, get_catalog

        default = get_catalog().default(ModelRole.EMBEDDING)
    except Exception as exc:  # noqa: BLE001 - reported to the caller as "no model"
        logger.warning("Model catalog unavailable for retrieval: %s", type(exc).__name__)
        return None
    return default.model if default is not None else None


@dataclass
class InProcessExampleRetriever:
    """BM25 / embedding retrieval over the dataset corpus, in the process.

    Semantic retrieval embeds the query with ``embed_query`` (query instruction for Qwen3-Embedding
    models) and the corpus as documents (``encode``), through the remote ``/v1/embeddings`` endpoint
    (PLAN rule 10). Corpus embeddings are computed once per (model, target) and also land in the
    persistent embedding cache.
    """

    corpus: list[CorpusEntry] = field(default_factory=dataset_corpus)
    embedding_model: str | None = None
    embedder_factory: EmbedderFactory = _default_embedder_factory
    _bm25: dict[str, BM25Index] = field(default_factory=dict, init=False, repr=False)
    _embedders: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _matrices: dict[tuple[str, str], Any] = field(default_factory=dict, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @property
    def index_version(self) -> str:
        """Identifies the corpus (and the embedding model) the results came from."""
        digest = hashlib.sha256()
        for entry in self.corpus:
            digest.update(f"{entry.item_id}|{entry.diagram_id}|".encode())
            digest.update(entry.specification.encode())
            digest.update(entry.diagram.encode())
        version = f"inprocess:{digest.hexdigest()[:12]}"
        model = self.embedding_model
        return f"{version}:{model}" if model else version

    def _texts(self, target: RetrievalTarget) -> list[str]:
        if target == "diagram":
            return [entry.diagram for entry in self.corpus]
        return [entry.specification for entry in self.corpus]

    def retrieve(
        self,
        query_text: str,
        *,
        k: int,
        mode: RetrievalMode,
        datasets: list[str] | None = None,
        exclude_item_ids: set[str] | frozenset[str] = frozenset(),
        target: RetrievalTarget = "spec",
    ) -> list[RetrievedExample]:
        if k <= 0 or not self.corpus:
            return []
        if mode == "lexical":
            scores = self._lexical_scores(query_text, target)
        elif mode == "semantic":
            scores = self._semantic_scores(query_text, target)
        else:
            raise ValueError(f"Unsupported retrieval mode: {mode!r}")
        return _rank(
            self.corpus, scores, k=k, datasets=datasets, exclude_item_ids=exclude_item_ids
        )

    def _lexical_scores(self, query_text: str, target: RetrievalTarget) -> list[float]:
        with self._lock:
            index = self._bm25.get(target)
            if index is None:
                index = self._bm25[target] = BM25Index(self._texts(target))
        return index.scores(query_text)

    def _semantic_scores(self, query_text: str, target: RetrievalTarget) -> list[float]:
        import numpy as np

        model = self.embedding_model or default_retrieval_embedding_model()
        if not model:
            raise RuntimeError("Semantic retrieval needs an embedding model; none is configured.")
        self.embedding_model = model
        with self._lock:
            embedder = self._embedders.get(model)
            if embedder is None:
                embedder = self._embedders[model] = self.embedder_factory(model)
            matrix = self._matrices.get((model, target))
            if matrix is None:
                matrix = _normalize(np.asarray(embedder.encode(self._texts(target)), dtype=np.float64))
                self._matrices[(model, target)] = matrix
        query = _normalize(np.asarray(embedder.embed_query(query_text), dtype=np.float64)[None, :])[0]
        return [float(value) for value in matrix @ query]


def _normalize(matrix: Any) -> Any:
    import numpy as np

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


DEFAULT_SEARCH_SERVICE_URL = "http://search:8000"
_TARGETS = {"spec": "specifications", "specifications": "specifications", "diagram": "diagrams", "diagrams": "diagrams"}


class SearchServiceError(RuntimeError):
    """The search service answered with an error status (the message has no URL or host)."""


class HttpExampleRetriever:
    """Retrieval through the search service (M2): the single HTTP implementation of ``ExampleRetriever``.

    ``uml_generator.search.client`` re-exports it under the same name (the former M2 client was merged here).

    Flow: ``POST {base}/v1/search/{specifications|diagrams}/from-text`` with ``exclude_item_ids`` and
    ``datasets``, then ``GET {base}/v1/items/{item_id}`` for the specification and the base diagrams of each
    hit (search hits carry no full text; item details are cached per index version).

    - One example per item, best first; more pages are fetched when exclusions or repeated items thin out a
      page.
    - Only ``base`` diagrams: a diagram hit uses the matched base diagram (``diagram_id``, or the id suffix
      ``<item_id>/<diagram_id>``); a specification hit uses the item's first base diagram (``v0_base``).
    - ``target="diagram"`` searches the base diagrams from the text; that route is semantic only (M0
      contract), so the mode is forced to ``semantic``.
    - Exclusions and the dataset filter are enforced by the service and checked again here.
    - ``index_version`` (alias ``last_index_version``) is the index version of the last page.
    """

    def __init__(
        self,
        base_url: str | None = None,
        *,
        target: str = "spec",
        timeout: float = 30.0,
        session: Any = None,
    ) -> None:
        url = base_url or os.environ.get(SEARCH_SERVICE_URL_VARIABLE) or DEFAULT_SEARCH_SERVICE_URL
        self.base_url = url.rstrip("/")
        if target not in _TARGETS:
            raise ValueError(f"Unknown retrieval target {target!r}.")
        self.target = target
        self.timeout = timeout
        if session is None:
            import requests

            session = requests.Session()
        self.session = session
        self.index_version: str | None = None
        self._items: dict[tuple[str | None, str], dict[str, Any]] = {}

    @property
    def last_index_version(self) -> str | None:
        return self.index_version

    @staticmethod
    def _check(response: Any, what: str) -> Any:
        status = getattr(response, "status_code", 200)
        if status != 200:
            raise SearchServiceError(f"Search service returned HTTP {status} for {what}.")
        return response.json()

    def _item(self, item_id: str) -> dict[str, Any]:
        key = (self.index_version, item_id)
        if key not in self._items:
            if any(version != self.index_version for version, _ in self._items):  # index rebuilt: drop old items
                self._items = {k: v for k, v in self._items.items() if k[0] == self.index_version}
            response = self.session.get(f"{self.base_url}/v1/items/{item_id}", timeout=self.timeout)
            self._items[key] = self._check(response, f"item {item_id!r}")
        return self._items[key]

    def retrieve(
        self,
        query_text: str,
        *,
        k: int,
        mode: RetrievalMode = "lexical",
        datasets: list[str] | None = None,
        exclude_item_ids: Iterable[str] = frozenset(),
        target: str | None = None,
    ) -> list[RetrievedExample]:
        """``target`` (``"spec"`` | ``"diagram"``) overrides the instance's default target."""
        if k <= 0:
            return []
        search_target = _TARGETS.get(target or self.target)
        if search_target is None:
            raise ValueError(f"Unknown retrieval target {target!r}.")
        excluded = set(exclude_item_ids)
        path = f"/v1/search/{search_target}/from-text"
        page_size = min(50, max(k + len(excluded), 10))
        examples: list[RetrievedExample] = []
        seen: set[str] = set()
        page_number = 1
        while len(examples) < k:
            body = {
                "query": query_text,
                # diagrams-from-text is semantic only (cross-modal, M0 search contract)
                "mode": "semantic" if search_target == "diagrams" else mode,
                "datasets": list(datasets) if datasets is not None else None,
                "exclude_item_ids": sorted(excluded),
                "page": page_number,
                "page_size": page_size,
                "with_snippets": False,
            }
            response = self.session.post(f"{self.base_url}{path}", json=body, timeout=self.timeout)
            page = self._check(response, path)
            self.index_version = page.get("index_version") or self.index_version
            hits = page.get("hits") or []
            for hit in hits:
                example = self._example(hit, excluded, seen, datasets)
                if example is None:
                    continue
                seen.add(example.item_id)
                examples.append(example)
                if len(examples) >= k:
                    break
            if not hits or page_number * page_size >= int(page.get("total", len(hits))):
                break
            page_number += 1
        return examples

    def _example(
        self, hit: Mapping[str, Any], excluded: set[str], seen: set[str], datasets: list[str] | None
    ) -> RetrievedExample | None:
        item_id = hit["item_id"]
        if item_id in excluded or item_id in seen:
            return None
        if datasets is not None and hit.get("dataset") not in datasets:
            return None
        item = self._item(item_id)
        diagrams = [d for d in item.get("diagrams", []) if str(d.get("diagram_id", "")).endswith(f"_{BASE_TAG}")]
        if not diagrams:
            return None
        hit_id = str(hit.get("id", ""))
        wanted = hit.get("diagram_id") or (hit_id.split("/", 1)[1] if "/" in hit_id else None)
        chosen = next((d for d in diagrams if d["diagram_id"] == wanted), None) or min(
            diagrams, key=lambda d: d["diagram_id"]
        )
        return RetrievedExample(
            item_id=item_id,
            diagram_id=chosen["diagram_id"],
            score=float(hit.get("score", 0.0)),
            specification=item["specification"],
            diagram=chosen["content"],
        )


_DEFAULT_RETRIEVER: ExampleRetriever | None = None
_DEFAULT_LOCK = threading.Lock()


def get_example_retriever(environ: Mapping[str, str] | None = None) -> ExampleRetriever:
    """The process-wide retriever: the search service when ``SEARCH_SERVICE_URL`` is set, else in-process.

    Args:
        environ: Environment to read (default ``os.environ``). Passing one builds a fresh retriever.
    """
    global _DEFAULT_RETRIEVER
    if environ is not None:
        return _make_retriever(environ)
    with _DEFAULT_LOCK:
        if _DEFAULT_RETRIEVER is None:
            _DEFAULT_RETRIEVER = _make_retriever(os.environ)
        return _DEFAULT_RETRIEVER


def set_example_retriever(retriever: ExampleRetriever | None) -> None:
    """Overrides (or resets with ``None``) the process-wide retriever (tests, CLI)."""
    global _DEFAULT_RETRIEVER
    with _DEFAULT_LOCK:
        _DEFAULT_RETRIEVER = retriever


def _make_retriever(environ: Mapping[str, str]) -> ExampleRetriever:
    url = environ.get(SEARCH_SERVICE_URL_VARIABLE)
    if url:
        return HttpExampleRetriever(base_url=url)
    return InProcessExampleRetriever(embedding_model=environ.get(RETRIEVAL_EMBEDDING_MODEL_VARIABLE) or None)


def retriever_index_version(retriever: ExampleRetriever) -> str | None:
    """The retriever's ``index_version`` attribute, if it has one."""
    version = getattr(retriever, "index_version", None)
    return version if isinstance(version, str) else None
