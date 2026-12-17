from __future__ import annotations

"""Cached access to the embedding backends and to computed embedding vectors.

Two backends implement the `TextEmbedder` interface (`evalutation/code_embedding.py`):
- `st-hf`: in-process sentence-transformers (`CodeEmbedding`), used by the ICSA replication CLI;
- `llamacpp-gguf`: the remote `/v1/embeddings` endpoint (`RemoteEmbeddingClient`), used by the
  services and new code.

`EmbeddingVectorCache` stores the vectors computed through the remote endpoint, keyed by
(endpoint identity + model, text sent to the endpoint); `RemoteEmbeddingClient.cache_key` builds the
first part from the endpoint host and API path (never the token). It is in memory, and also on disk (SQLite) when
`EMBEDDING_CACHE_PATH` is set.
"""

import hashlib
import os
import sqlite3
import threading
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import numpy as np

if TYPE_CHECKING:
    from uml_generator.evalutation.code_embedding import CodeEmbedding, TextEmbedder
    from uml_generator.inference.clients.remote_embedding_client import RemoteEmbeddingClient

EMBEDDING_CACHE_PATH_VARIABLE = "EMBEDDING_CACHE_PATH"

BACKEND_SENTENCE_TRANSFORMERS = "st-hf"
BACKEND_REMOTE = "llamacpp-gguf"

EmbedderFactory = Callable[[str], "TextEmbedder"]


@lru_cache(maxsize=4)
def get_code_embedding(model_name: str) -> CodeEmbedding:
    """Retrieves a cached instance of a CodeEmbedding model.

    Args:
        model_name (str): The name of the embedding model to instantiate.

    Returns:
        CodeEmbedding: An instance of the code embedding model.

    Raises:
        ValueError: If the provided model_name is empty.
    """
    if not model_name:
        raise ValueError("Embedding model name must not be empty.")

    from uml_generator.evalutation.code_embedding import CodeEmbedding

    return CodeEmbedding(model_name)


@lru_cache(maxsize=8)
def get_remote_embedding(model_name: str) -> RemoteEmbeddingClient:
    """Retrieves a cached RemoteEmbeddingClient for the configured llama.cpp endpoint.

    The endpoint comes from `LLAMA_CPP_BASE_URL` / `LLAMA_CPP_API_KEY`.

    Args:
        model_name: The embedding model name exposed by the endpoint.

    Returns:
        The remote embedding client.

    Raises:
        ValueError: If the provided model_name is empty or no endpoint is configured.
    """
    if not model_name:
        raise ValueError("Embedding model name must not be empty.")

    from uml_generator.inference.clients.remote_embedding_client import (
        RemoteEmbeddingClient,
    )

    return RemoteEmbeddingClient.from_env(model_name)


def get_embedder(model_name: str, backend: str = BACKEND_SENTENCE_TRANSFORMERS) -> TextEmbedder:
    """Retrieves a cached embedder for a backend id.

    Args:
        model_name: The embedding model name.
        backend: `st-hf` (in-process sentence-transformers) or `llamacpp-gguf` (remote).

    Returns:
        The embedder.

    Raises:
        ValueError: If the backend is unknown.
    """
    if backend == BACKEND_SENTENCE_TRANSFORMERS:
        return get_code_embedding(model_name)
    if backend == BACKEND_REMOTE:
        return get_remote_embedding(model_name)
    raise ValueError(f"Unknown embedding backend: {backend!r}")


class EmbeddingVectorCache:
    """Cache of embedding vectors keyed by (model key, text).

    The model key is opaque to the cache; `RemoteEmbeddingClient` passes `<endpoint>|<model>`.

    Vectors live in a bounded in-memory LRU map. With a `path`, they are also stored in a
    SQLite file, so they survive restarts (e.g. a Docker volume).
    """

    def __init__(self, path: str | Path | None = None, max_memory_items: int = 50_000) -> None:
        """Initializes the cache.

        Args:
            path: Optional SQLite file for the persistent cache.
            max_memory_items: Maximum number of vectors kept in memory.
        """
        self._memory: OrderedDict[tuple[str, str], np.ndarray] = OrderedDict()
        self._max_memory_items = max_memory_items
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None

        if path is not None:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(str(path), check_same_thread=False)
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS embeddings ("
                "model TEXT NOT NULL, text_sha256 TEXT NOT NULL, dim INTEGER NOT NULL, "
                "vector BLOB NOT NULL, PRIMARY KEY (model, text_sha256))"
            )
            self._db.commit()

    @staticmethod
    def _digest(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get(self, model: str, text: str) -> np.ndarray | None:
        """Returns the cached vector of a text, or None."""
        key = (model, self._digest(text))

        with self._lock:
            vector = self._memory.get(key)
            if vector is not None:
                self._memory.move_to_end(key)
                return vector

            if self._db is None:
                return None

            row = self._db.execute(
                "SELECT vector FROM embeddings WHERE model = ? AND text_sha256 = ?",
                key,
            ).fetchone()

            if row is None:
                return None

            vector = np.frombuffer(row[0], dtype=np.float32).copy()
            self._remember(key, vector)
            return vector

    def put(self, model: str, text: str, vector: np.ndarray) -> None:
        """Stores the vector of a text."""
        key = (model, self._digest(text))
        vector = np.asarray(vector, dtype=np.float32)

        with self._lock:
            self._remember(key, vector)

            if self._db is not None:
                self._db.execute(
                    "INSERT OR REPLACE INTO embeddings (model, text_sha256, dim, vector) "
                    "VALUES (?, ?, ?, ?)",
                    (*key, int(vector.shape[0]), vector.tobytes()),
                )
                self._db.commit()

    def __len__(self) -> int:
        with self._lock:
            return len(self._memory)

    def _remember(self, key: tuple[str, str], vector: np.ndarray) -> None:
        self._memory[key] = vector
        self._memory.move_to_end(key)
        while len(self._memory) > self._max_memory_items:
            self._memory.popitem(last=False)


_DEFAULT_VECTOR_CACHE: EmbeddingVectorCache | None = None
_DEFAULT_VECTOR_CACHE_LOCK = threading.Lock()


def get_vector_cache() -> EmbeddingVectorCache:
    """Returns the process-wide vector cache (persistent if `EMBEDDING_CACHE_PATH` is set)."""
    global _DEFAULT_VECTOR_CACHE

    with _DEFAULT_VECTOR_CACHE_LOCK:
        if _DEFAULT_VECTOR_CACHE is None:
            _DEFAULT_VECTOR_CACHE = EmbeddingVectorCache(
                os.environ.get(EMBEDDING_CACHE_PATH_VARIABLE) or None
            )
        return _DEFAULT_VECTOR_CACHE
