"""Example retrieval for prompting (PLAN M1: RAG and similarity-based few-shot selection).

``ExampleRetriever`` is the seam between prompt construction and search:

- ``InProcessExampleRetriever``: BM25 (lexical) and remote embeddings (semantic) over the dataset
  specifications, computed in the process. Used by the CLI and by the generation service when no search
  service is configured.
- ``HttpExampleRetriever``: the M2 search service (``SEARCH_SERVICE_URL``), through the M0 search
  contract (``POST /v1/search/{target}/from-text`` + ``GET /v1/items/{item_id}``).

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


@dataclass
class HttpExampleRetriever:
    """Retrieval through the search service (M2), using the M0 search contract.

    Flow: ``POST {base}/v1/search/{specifications|diagrams}/from-text`` with ``exclude_item_ids`` and
    ``datasets``, then ``GET {base}/v1/items/{item_id}`` for the specification and the base diagram of
    each hit (search hits carry no full text).

    TODO(M2): verify against the real search service (score scale, ``index_version`` in the page, and
    whether diagram hits from text return the ``v<N>_base`` diagram id to use instead of the first
    alternative). Covered by unit tests with a fake session only.
    """

    base_url: str
    timeout: float = 30.0
    session: Any = None
    index_version: str | None = None

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        if self.session is None:
            import requests

            self.session = requests.Session()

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
        if k <= 0:
            return []
        search_target = "diagrams" if target == "diagram" else "specifications"
        body = {
            "query": query_text,
            # diagrams-from-text is semantic only (cross-modal, M0 search contract)
            "mode": "semantic" if target == "diagram" else mode,
            "datasets": datasets,
            "exclude_item_ids": sorted(exclude_item_ids),
            "page": 1,
            "page_size": min(50, max(k, 1) + len(exclude_item_ids)),
            "with_snippets": False,
        }
        response = self.session.post(
            f"{self.base_url}/v1/search/{search_target}/from-text", json=body, timeout=self.timeout
        )
        response.raise_for_status()
        page = response.json()
        self.index_version = page.get("index_version") or self.index_version

        examples: list[RetrievedExample] = []
        seen: set[str] = set()
        for hit in page.get("hits", []):
            item_id = hit["item_id"]
            if item_id in exclude_item_ids or item_id in seen:
                continue
            if datasets is not None and hit.get("dataset") not in datasets:
                continue
            detail = self.session.get(f"{self.base_url}/v1/items/{item_id}", timeout=self.timeout)
            detail.raise_for_status()
            item = detail.json()
            diagrams = [d for d in item.get("diagrams", []) if str(d.get("diagram_id", "")).endswith("_base")]
            if not diagrams:
                continue
            wanted = hit["id"].split("/", 1)[1] if "/" in hit.get("id", "") else None
            chosen = next((d for d in diagrams if d["diagram_id"] == wanted), None) or sorted(
                diagrams, key=lambda d: d["diagram_id"]
            )[0]
            seen.add(item_id)
            examples.append(
                RetrievedExample(
                    item_id=item_id,
                    diagram_id=chosen["diagram_id"],
                    score=float(hit.get("score", 0.0)),
                    specification=item["specification"],
                    diagram=chosen["content"],
                )
            )
            if len(examples) >= k:
                break
        return examples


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
