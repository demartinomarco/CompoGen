"""Embeddings through an OpenAI-compatible `/v1/embeddings` endpoint (llama-server / llama-swap).

`RemoteEmbeddingClient` implements the `TextEmbedder` interface of the in-process
`CodeEmbedding` (`evalutation/code_embedding.py`), so the embedding metrics, the structural
similarity node matching, search and the MCP tools can use either backend. It never loads
model weights, and it imports torch only when a caller asks for tensors.

Instruction prefixes: the ICSA metrics embed both sides without any prompt (sentence-transformers'
`encode` without `prompt_name`, and Qwen3-Embedding's document prompt is empty), so `encode`,
`similarity` and `compute_embedding_matrix` send the texts as documents. Retrieval queries
(search, M2) use `embed_query`, which applies the Qwen3-Embedding query format
`Instruct: {instruction}\\nQuery:{text}` for Qwen3-Embedding models.
"""
from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any

import numpy as np
import requests

from uml_generator.domains.models import Experiment
from uml_generator.evalutation.embedding_cache import (
    BACKEND_REMOTE,
    EmbeddingVectorCache,
    get_vector_cache,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.env import (
    LLAMA_CPP_API_KEY_VARIABLE,
    LLAMA_CPP_BASE_URL_VARIABLE,
    endpoint_identity,
    normalize_openai_base_url,
)

QWEN3_EMBEDDING_QUERY_TEMPLATE = "Instruct: {instruction}\nQuery:{text}"
# Default query instruction of Qwen3-Embedding (its sentence-transformers "query" prompt).
DEFAULT_QUERY_INSTRUCTION = (
    "Given a web search query, retrieve relevant passages that answer the query"
)


def default_query_template(model_name: str) -> str | None:
    """Returns the query template of a model family, or None if queries are sent as they are.

    Args:
        model_name: The embedding model name.

    Returns:
        A template with `{instruction}` and `{text}` placeholders, or None.
    """
    normalized = model_name.lower().replace("_", "-")
    if "qwen3-embedding" in normalized:
        return QWEN3_EMBEDDING_QUERY_TEMPLATE
    return None


class RemoteEmbeddingClient:
    """Embedding client for an OpenAI-compatible `/v1/embeddings` endpoint."""

    backend_id = BACKEND_REMOTE

    def __init__(
        self,
        model_name: str,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 120.0,
        batch_size: int = 32,
        query_template: str | None = None,
        document_template: str = "{text}",
        cache: EmbeddingVectorCache | None = None,
        session: requests.Session | None = None,
    ) -> None:
        """Initializes the client.

        Args:
            model_name: The embedding model name exposed by the endpoint (llama-swap routes on it).
            base_url: The endpoint URL (server root or `/v1` API root).
            api_key: Optional bearer token.
            timeout: Request timeout in seconds.
            batch_size: Maximum number of texts per request.
            query_template: Template for `embed_query`; defaults by model family
                (Qwen3-Embedding: `Instruct: {instruction}\\nQuery:{text}`).
            document_template: Template for documents (`{text}`: sent as they are).
            cache: Vector cache; defaults to the process-wide cache.
            session: Optional requests session (tests inject a fake one).
        """
        if not model_name:
            raise ValueError("Embedding model name must not be empty.")

        self.model_name = model_name
        self._base_url = normalize_openai_base_url(base_url)
        # Cache namespace: endpoint identity (host + API path, never the token) and model, so two
        # endpoints serving a model under the same name do not share persistent cache entries.
        self.cache_key = f"{endpoint_identity(base_url)}|{model_name}"
        self._api_key = api_key
        self._timeout = timeout
        self._batch_size = max(1, batch_size)
        self._query_template = (
            query_template if query_template is not None else default_query_template(model_name)
        )
        self._document_template = document_template
        self._cache = cache if cache is not None else get_vector_cache()
        self._session = session or requests.Session()

    @classmethod
    def from_env(cls, model_name: str, **kwargs: Any) -> RemoteEmbeddingClient:
        """Creates a client for `LLAMA_CPP_BASE_URL` / `LLAMA_CPP_API_KEY`.

        Args:
            model_name: The embedding model name.
            **kwargs: Further constructor arguments.

        Returns:
            The client.

        Raises:
            ValueError: If `LLAMA_CPP_BASE_URL` is not set.
        """
        base_url = kwargs.pop("base_url", None) or os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
        if not base_url:
            raise ValueError(
                f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set: no embedding endpoint configured."
            )
        api_key = kwargs.pop("api_key", None) or os.environ.get(LLAMA_CPP_API_KEY_VARIABLE)
        return cls(model_name, base_url=base_url, api_key=api_key, **kwargs)

    # TextEmbedder interface -------------------------------------------------------------

    def encode(
        self,
        sentences: str | Sequence[str],
        *,
        convert_to_tensor: bool = False,
        show_progress_bar: bool = False,
        normalize_embeddings: bool = False,
    ) -> Any:
        """Embeds one text (1-D result) or a list of texts (2-D result) as documents.

        Args:
            sentences: The text or texts.
            convert_to_tensor: Return a torch tensor instead of a numpy array.
            show_progress_bar: Ignored (kept for interface compatibility).
            normalize_embeddings: L2-normalise the vectors.

        Returns:
            A numpy array, or a torch tensor if `convert_to_tensor`.
        """
        single = isinstance(sentences, str)
        texts = [sentences] if single else list(sentences)
        vectors = self._embed_texts([self._document_template.format(text=t) for t in texts])

        if normalize_embeddings:
            vectors = _normalize_rows(vectors)

        result = vectors[0] if single else vectors

        if convert_to_tensor:
            import torch

            return torch.from_numpy(np.ascontiguousarray(result))

        return result

    def embed(self, text: str) -> np.ndarray:
        """Embeds one text as a document.

        Args:
            text: The text.

        Returns:
            The embedding vector.
        """
        return self.encode(text)

    def similarity(self, code1: str, code2: str) -> float:
        """Cosine similarity of two texts embedded as documents.

        Args:
            code1: The first text.
            code2: The second text.

        Returns:
            The cosine similarity.
        """
        vectors = _normalize_rows(self.encode([code1, code2]))
        return float(vectors[0] @ vectors[1])

    def compute_embedding_matrix(
        self,
        experiments: list[Experiment],
        references: list[str],
    ) -> list[list[float]]:
        """Cosine similarities between references (rows) and generated diagrams (columns).

        Same computation as `CodeEmbedding.compute_embedding_matrix`: only the extracted
        diagram of each experiment is embedded.

        Args:
            experiments: The experiments with the generated diagrams.
            references: The reference texts.

        Returns:
            The similarity matrix as nested lists.
        """
        generated = [
            PlantUMLExtractor.extract(experiment.generated_diagram)
            for experiment in experiments
        ]

        reference_embeddings = self.encode(references, normalize_embeddings=True)
        generated_embeddings = self.encode(generated, normalize_embeddings=True)

        return (reference_embeddings @ generated_embeddings.T).astype(np.float32).tolist()

    # Retrieval helpers ------------------------------------------------------------------

    def embed_query(self, text: str, instruction: str | None = None) -> np.ndarray:
        """Embeds a retrieval query, with the model's query instruction if it has one.

        Args:
            text: The query.
            instruction: The task instruction (Qwen3-Embedding); defaults to the model's
                default retrieval instruction.

        Returns:
            The embedding vector.
        """
        if self._query_template is None:
            prompt = text
        else:
            prompt = self._query_template.format(
                instruction=instruction or DEFAULT_QUERY_INSTRUCTION,
                text=text,
            )
        return self._embed_texts([prompt])[0]

    # Internals --------------------------------------------------------------------------

    def _embed_texts(self, texts: list[str]) -> np.ndarray:
        """Embeds the exact texts given, using the vector cache.

        Args:
            texts: The texts to send.

        Returns:
            A 2-D float32 array, one row per text.
        """
        vectors: list[np.ndarray | None] = [
            self._cache.get(self.cache_key, text) for text in texts
        ]
        missing = [i for i, vector in enumerate(vectors) if vector is None]

        unique_missing = list(dict.fromkeys(texts[i] for i in missing))
        computed: dict[str, np.ndarray] = {}
        for start in range(0, len(unique_missing), self._batch_size):
            batch = unique_missing[start : start + self._batch_size]
            for text, vector in zip(batch, self._request(batch)):
                computed[text] = vector
                self._cache.put(self.cache_key, text, vector)

        for i in missing:
            vectors[i] = computed[texts[i]]

        if not vectors:
            return np.zeros((0, 0), dtype=np.float32)

        return np.vstack(vectors).astype(np.float32, copy=False)

    def _request(self, batch: list[str]) -> list[np.ndarray]:
        """Sends one `/v1/embeddings` request.

        Args:
            batch: The texts.

        Returns:
            One vector per text, in order.

        Raises:
            RuntimeError: If the endpoint returns an error or an unexpected payload.
        """
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        response = self._session.post(
            f"{self._base_url}/embeddings",
            json={"model": self.model_name, "input": batch, "encoding_format": "float"},
            headers=headers,
            timeout=self._timeout,
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Embedding request for model {self.model_name!r} failed with HTTP "
                f"{response.status_code}: {response.text[:500]}"
            )

        items = response.json().get("data")
        if not isinstance(items, list) or len(items) != len(batch):
            raise RuntimeError(
                f"Unexpected embedding response for model {self.model_name!r}: "
                f"expected {len(batch)} vectors."
            )

        items = sorted(items, key=lambda item: item.get("index", 0))
        return [np.asarray(item["embedding"], dtype=np.float32) for item in items]


def _normalize_rows(vectors: np.ndarray) -> np.ndarray:
    """L2-normalises a vector or the rows of a matrix."""
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.clip(norms, 1.0e-12, None)
