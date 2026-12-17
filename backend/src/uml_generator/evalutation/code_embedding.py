"""
This module provides functionality for generating and comparing code embeddings
using sentence-transformers, specifically optimized for 4-bit quantization.

`CodeEmbedding` is the in-process backend used by the ICSA replication CLI (backend id
`st-hf`). Services use `RemoteEmbeddingClient` (`inference/clients/remote_embedding_client.py`,
backend id `llamacpp-gguf`), which implements the same `TextEmbedder` interface. The heavy
imports (torch, sentence-transformers, transformers) happen only when a `CodeEmbedding` is
created, so importing this module does not need the `[replication]` dependencies.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from uml_generator.domains.models import Experiment
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor

if TYPE_CHECKING:
    import torch


@runtime_checkable
class TextEmbedder(Protocol):
    """Interface of the embedding backends used by the metrics.

    `encode` follows `SentenceTransformer.encode` for the arguments the metrics use.
    """

    def encode(
        self,
        sentences: str | list[str],
        *,
        convert_to_tensor: bool = False,
        show_progress_bar: bool = False,
        normalize_embeddings: bool = False,
    ) -> Any:
        """Embeds one text (1-D result) or a list of texts (2-D result)."""
        ...

    def embed(self, text: str) -> Any:
        """Embeds one text."""
        ...

    def similarity(self, code1: str, code2: str) -> float:
        """Cosine similarity of two texts."""
        ...

    def compute_embedding_matrix(
        self,
        experiments: list[Experiment],
        references: list[str],
    ) -> list[list[float]]:
        """Cosine similarities between references (rows) and generated diagrams (columns)."""
        ...


class CodeEmbedding:
    """
    Handles the generation of code embeddings and calculation of similarity scores.

    This class uses a SentenceTransformer model with 4-bit quantization to
    efficiently compute embeddings for code snippets and diagrams.
    """

    backend_id = "st-hf"

    def __init__(self, model_name):
        """
        Initializes the CodeEmbedding instance with a specified model.

        Args:
            model_name (str): The name or path of the sentence-transformer model to load.
        """
        import torch
        from sentence_transformers import SentenceTransformer
        from transformers import BitsAndBytesConfig

        logger = logging.getLogger(__name__)
        logger.info(f"Loading embedding model (4-bit): {model_name}")

        self.model_name = model_name

        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
        )

        self.model = SentenceTransformer(
            model_name,
            model_kwargs={
                "quantization_config": bnb_config,
                "device_map": "auto",
            },
        )

    def encode(
        self,
        sentences: str | list[str],
        *,
        convert_to_tensor: bool = False,
        show_progress_bar: bool = False,
        normalize_embeddings: bool = False,
    ) -> Any:
        """
        Embeds one text or a list of texts with the underlying SentenceTransformer.

        Args:
            sentences: The text or texts to embed.
            convert_to_tensor: Whether to return a torch tensor.
            show_progress_bar: Whether to show a progress bar.
            normalize_embeddings: Whether to L2-normalise the embeddings.

        Returns:
            The embeddings, as returned by `SentenceTransformer.encode`.
        """
        return self.model.encode(
            sentences,
            convert_to_tensor=convert_to_tensor,
            show_progress_bar=show_progress_bar,
            normalize_embeddings=normalize_embeddings,
        )

    def embed(self, text: str) -> torch.Tensor:
        """
        Generates an embedding for the given text.

        Args:
            text (str): The input text to be embedded.

        Returns:
            torch.Tensor: The embedding tensor for the input text.
        """
        return self.model.encode(text, convert_to_tensor=True, show_progress_bar=False)

    def similarity(self, code1: str, code2: str) -> float:
        """
        Computes the cosine similarity between two pieces of code.

        Args:
            code1 (str): The first code snippet.
            code2 (str): The second code snippet.

        Returns:
            float: The cosine similarity score between the two snippets.
        """
        from sentence_transformers import util

        emb1 = self.embed(code1)
        emb2 = self.embed(code2)
        return float(util.cos_sim(emb1, emb2))

    def compute_embedding_matrix(
            self,
            experiments: list[Experiment],
            references: list[str],
    ) -> list[list[float]]:
        # embed only the diagram, like the other metrics: raw outputs may carry markdown fences,
        # explanations or continued prompt text (e.g. an invented next example) around it
        """
        Computes a similarity matrix between reference embeddings and generated diagrams.

        Args:
            experiments (list[Experiment]): A list of Experiment objects containing generated diagrams.
            references (list[str]): A list of reference code snippets or diagrams.

        Returns:
            list[list[float]]: A 2D list representing the similarity matrix.
        """
        generated_diagrams = [
            PlantUMLExtractor.extract(experiment.generated_diagram)
            for experiment in experiments
        ]

        reference_embeddings = self.model.encode(
            references,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        generated_embeddings = self.model.encode(
            generated_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        similarity_matrix = reference_embeddings @ generated_embeddings.T
        return similarity_matrix.float().cpu().numpy().tolist()
