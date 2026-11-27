"""Embedders used to build and query the search indices.

- ``RemoteSearchEmbedder`` wraps ``RemoteEmbeddingClient`` (the llama.cpp ``/v1/embeddings`` endpoint,
  default model ``embeddinggemma-2``). Documents (specifications, diagrams, sentence windows, node names)
  are embedded as plain text, like the ICSA embedding metrics. **Text queries** go through
  ``embed_query`` (the model family's query instruction, if it has one: Qwen3-Embedding); **diagram
  queries** are embedded as documents, so ``specifications/from-diagram`` compares in the same space as
  the intrinsic embedding metric and ``diagrams/from-diagram`` as the extrinsic one.
- ``HashingEmbedder`` is a deterministic bag-of-words feature-hashing embedder for tests and fully
  offline indices (``--embedder hashing``). Its model name starts with ``hashing-``.

The embedding model of an index is recorded in its metadata; queries always use the same model.
"""
from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np

from uml_generator.search.text import tokenize

DEFAULT_SEARCH_EMBEDDING_MODEL = "embeddinggemma-2"
SEARCH_EMBEDDING_MODEL_ENV = "SEARCH_EMBEDDING_MODEL"
HASHING_PREFIX = "hashing-"


@runtime_checkable
class SearchEmbedder(Protocol):
    model_name: str

    def embed_documents(self, texts: Sequence[str], *, normalize: bool = True) -> np.ndarray:
        """One row per text (float32); L2-normalised unless ``normalize=False``."""
        ...

    def embed_query(self, text: str) -> np.ndarray:
        """L2-normalised query vector."""
        ...


def normalize_rows(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.clip(norms, 1.0e-12, None)


def default_embedding_model() -> str:
    return (
        os.environ.get(SEARCH_EMBEDDING_MODEL_ENV)
        or os.environ.get("DEFAULT_EMBEDDING_MODEL")
        or DEFAULT_SEARCH_EMBEDDING_MODEL
    )


class RemoteSearchEmbedder:
    """``SearchEmbedder`` over the remote endpoint (vectors cached by ``EmbeddingVectorCache``)."""

    def __init__(self, client) -> None:  # client: RemoteEmbeddingClient (duck-typed for tests)
        self.client = client
        self.model_name = client.model_name

    @classmethod
    def from_env(cls, model_name: str | None = None) -> "RemoteSearchEmbedder":
        from uml_generator.inference.clients.remote_embedding_client import RemoteEmbeddingClient

        return cls(RemoteEmbeddingClient.from_env(model_name or default_embedding_model()))

    def embed_documents(self, texts: Sequence[str], *, normalize: bool = True) -> np.ndarray:
        texts = list(texts)
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        vectors = np.asarray(self.client.encode(texts), dtype=np.float32)
        return normalize_rows(vectors) if normalize else vectors

    def embed_query(self, text: str) -> np.ndarray:
        return normalize_rows(np.asarray(self.client.embed_query(text), dtype=np.float32))


class HashingEmbedder:
    """Deterministic feature hashing of stemmed tokens (and token bigrams), L2-normalised."""

    def __init__(self, dims: int = 256) -> None:
        self.dims = dims
        self.model_name = f"{HASHING_PREFIX}{dims}"

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dims, dtype=np.float32)
        tokens = tokenize(text)
        features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for feature in features:
            digest = hashlib.md5(feature.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "little") % self.dims
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        if not vector.any():
            vector[0] = 1.0
        return vector

    def embed_documents(self, texts: Sequence[str], *, normalize: bool = True) -> np.ndarray:
        texts = list(texts)
        if not texts:
            return np.zeros((0, self.dims), dtype=np.float32)
        vectors = np.stack([self._vector(t) for t in texts])
        return normalize_rows(vectors) if normalize else vectors

    def embed_query(self, text: str) -> np.ndarray:
        return normalize_rows(self._vector(text))


def embedder_for_model(model_name: str) -> SearchEmbedder:
    """The embedder matching an index's recorded embedding model."""
    if model_name.startswith(HASHING_PREFIX):
        return HashingEmbedder(int(model_name[len(HASHING_PREFIX):] or 256))
    return RemoteSearchEmbedder.from_env(model_name)
