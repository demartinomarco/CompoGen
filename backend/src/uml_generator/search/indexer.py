"""Idempotent, versioned index builds.

The index version is ``s<schema>-<fingerprint[:12]>`` (``-lex`` appended for a lexical-only index); the
fingerprint is a SHA-256 over the schema version, the embedding model, the dataset version
(``storage/dataset_version.py``, shared with the calibration registry) and the documents (ids, titles,
texts, PlantUML, overview metadata). Re-running the indexer on unchanged data with the same model is a
no-op (``force=True`` rebuilds). A changed dataset or model gives a new version: new indices are written,
then the aliases are switched and the old versions dropped.

A **lexical-only** build (``lexical_only=True``, used when the embedding endpoint is unreachable) stores the
same documents without any embeddings: lexical search and item details work, the semantic and structural
modes answer 503 until a full build replaces it.

Embeddings added per document:

- specs: ``embedding`` (whole specification) and ``windows`` (2-sentence windows with their embeddings,
  for the semantic snippets);
- diagrams: ``embedding`` (the PlantUML source, as in the embedding metrics) and
  ``graph.node_embeddings`` (raw, un-normalised node-name embeddings for the structural re-rank mask).
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from uml_generator.search.backend import SCHEMA_VERSION, IndexInfo, SearchBackend
from uml_generator.search.documents import build_documents, load_overview
from uml_generator.search.embedding import SearchEmbedder
from uml_generator.search.text import sentence_windows
from uml_generator.storage.dataset_store import DATASET_ROOT, DatasetItem
from uml_generator.storage.dataset_version import dataset_version

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BuildResult:
    info: IndexInfo
    created: bool


def load_items(data_root: Path | None = None) -> list[DatasetItem]:
    from uml_generator.storage import dataset_store

    if data_root is None or Path(data_root).resolve() == DATASET_ROOT.resolve():
        return list(dataset_store.get_dataset_store().values())
    return list(dataset_store._load_dataset_store(Path(data_root)).values())


def fingerprint(
    specs: list[dict[str, Any]], diagrams: list[dict[str, Any]], embedding_model: str, dataset_version: str = ""
) -> str:
    payload = {
        "schema": SCHEMA_VERSION,
        "embedding_model": embedding_model,
        "dataset_version": dataset_version,
        "specs": [[d["id"], d["title"], d["text"], d.get("domain")] for d in specs],
        "diagrams": [[d["id"], d["title"], d["puml"], d.get("architectural_style")] for d in diagrams],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def embed_documents(specs: list[dict[str, Any]], diagrams: list[dict[str, Any]], embedder: SearchEmbedder) -> int:
    """Adds the embeddings in place and returns the vector dimension."""
    spec_vectors = embedder.embed_documents([d["text"] for d in specs])
    for doc, vector in zip(specs, spec_vectors):
        doc["embedding"] = [float(x) for x in vector]
        windows = sentence_windows(doc["text"])
        window_vectors = embedder.embed_documents(windows) if windows else []
        doc["windows"] = [
            {"text": text, "embedding": [float(x) for x in v]} for text, v in zip(windows, window_vectors)
        ]

    diagram_vectors = embedder.embed_documents([d["puml"] for d in diagrams])
    for doc, vector in zip(diagrams, diagram_vectors):
        doc["embedding"] = [float(x) for x in vector]
        names = doc["graph"]["node_names"]
        raw = embedder.embed_documents(names, normalize=False) if names else []
        doc["graph"]["node_embeddings"] = [[float(x) for x in v] for v in raw]

    vectors = spec_vectors if len(spec_vectors) else diagram_vectors
    return int(vectors.shape[1]) if len(vectors) else 0


LEXICAL_SUFFIX = "-lex"


@dataclass(frozen=True)
class IndexPlan:
    """What a build of the current data would produce, and how the active index compares."""

    version: str
    """Version of the full index for the current data and model."""
    fingerprint: str
    dataset_version: str
    current: IndexInfo | None
    specs: list[dict[str, Any]]
    diagrams: list[dict[str, Any]]

    @property
    def lexical_version(self) -> str:
        return self.version + LEXICAL_SUFFIX

    @property
    def state(self) -> str:
        """``ready`` (full index up to date), ``lexical`` (lexical-only index of the current data),
        ``stale`` (index of other data/model/schema) or ``missing``."""
        if self.current is None:
            return "missing"
        if self.current.version == self.version:
            return "ready"
        if self.current.version == self.lexical_version:
            return "lexical"
        return "stale"


def plan_index(
    backend: SearchBackend,
    embedding_model: str,
    *,
    items: list[DatasetItem] | None = None,
    data_root: Path | None = None,
) -> IndexPlan:
    """Expected version (dataset version + embedding model + schema + documents) vs the active index."""
    items = items if items is not None else load_items(data_root)
    root = Path(data_root) if data_root is not None else DATASET_ROOT
    specs, diagrams = build_documents(items, load_overview(root / "overview.csv"))
    data_version = dataset_version(items)
    digest = fingerprint(specs, diagrams, embedding_model, data_version)
    return IndexPlan(
        version=f"s{SCHEMA_VERSION}-{digest[:12]}", fingerprint=digest, dataset_version=data_version,
        current=backend.current(), specs=specs, diagrams=diagrams,
    )


def build_index(
    backend: SearchBackend,
    embedder: SearchEmbedder | None,
    *,
    items: list[DatasetItem] | None = None,
    data_root: Path | None = None,
    force: bool = False,
    drop_old: bool = True,
    lexical_only: bool = False,
    embedding_model: str | None = None,
) -> BuildResult:
    """Builds (or reuses) the index for the dataset items and activates it.

    Args:
        backend: The search backend.
        embedder: The document embedder (unused, may be None, with ``lexical_only``).
        items: Dataset items (default: ``data_root`` or ``resources/data``).
        data_root: Dataset root (also the location of ``overview.csv``).
        force: Rebuild even when the active index is up to date.
        drop_old: Drop older index versions after switching the aliases.
        lexical_only: Store the documents without embeddings. A full index of the same data is kept
            (it is a superset).
        embedding_model: Model recorded in the index (default ``embedder.model_name``; required with
            ``lexical_only`` and no embedder): the model the full index will use.
    """
    model = embedding_model or (embedder.model_name if embedder is not None else None)
    if not model:
        raise ValueError("build_index needs an embedder or an embedding_model.")
    plan = plan_index(backend, model, items=items, data_root=data_root)
    version = plan.lexical_version if lexical_only else plan.version
    current = plan.current
    if not force and current is not None and (current.version == version or (lexical_only and plan.state == "ready")):
        logger.info("Search index %s is up to date.", current.version)
        return BuildResult(info=current, created=False)

    specs, diagrams = plan.specs, plan.diagrams
    if lexical_only:
        dims = 0
    else:
        if embedder is None:
            raise ValueError("A full build needs an embedder.")
        dims = embed_documents(specs, diagrams, embedder)
    info = IndexInfo(
        version=version,
        embedding_model=model,
        dims=dims,
        built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        fingerprint=plan.fingerprint,
        counts={"specs": len(specs), "diagrams": len(diagrams)},
        lexical_only=lexical_only,
        dataset_version=plan.dataset_version,
    )
    backend.create_version(info, specs, diagrams)
    backend.activate(version, drop_old=drop_old)
    logger.info("Search index %s built (%d specs, %d diagrams%s).", version, len(specs), len(diagrams),
                ", lexical only" if lexical_only else "")
    return BuildResult(info=info, created=True)
