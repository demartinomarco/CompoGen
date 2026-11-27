"""Idempotent, versioned index builds.

The index version is ``s<schema>-<fingerprint[:12]>``; the fingerprint is a SHA-256 over the schema
version, the embedding model and the documents (ids, titles, texts, PlantUML). Re-running the indexer on
unchanged data with the same model is a no-op (``force=True`` rebuilds). A changed dataset or model gives
a new version: new indices are written, then the aliases are switched and the old versions dropped.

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


def fingerprint(specs: list[dict[str, Any]], diagrams: list[dict[str, Any]], embedding_model: str) -> str:
    payload = {
        "schema": SCHEMA_VERSION,
        "embedding_model": embedding_model,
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


def build_index(
    backend: SearchBackend,
    embedder: SearchEmbedder,
    *,
    items: list[DatasetItem] | None = None,
    data_root: Path | None = None,
    force: bool = False,
    drop_old: bool = True,
) -> BuildResult:
    """Builds (or reuses) the index for the dataset items and activates it."""
    items = items if items is not None else load_items(data_root)
    root = Path(data_root) if data_root is not None else DATASET_ROOT
    specs, diagrams = build_documents(items, load_overview(root / "overview.csv"))
    digest = fingerprint(specs, diagrams, embedder.model_name)
    version = f"s{SCHEMA_VERSION}-{digest[:12]}"

    current = backend.current()
    if not force and current is not None and current.version == version:
        logger.info("Search index %s is up to date.", version)
        return BuildResult(info=current, created=False)

    dims = embed_documents(specs, diagrams, embedder)
    info = IndexInfo(
        version=version,
        embedding_model=embedder.model_name,
        dims=dims,
        built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        fingerprint=digest,
        counts={"specs": len(specs), "diagrams": len(diagrams)},
    )
    backend.create_version(info, specs, diagrams)
    backend.activate(version, drop_old=drop_old)
    logger.info("Search index %s built (%d specs, %d diagrams).", version, len(specs), len(diagrams))
    return BuildResult(info=info, created=True)
