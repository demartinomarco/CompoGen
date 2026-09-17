"""
This module provides functionality for generating and comparing code embeddings
using sentence-transformers, specifically optimized for 4-bit quantization.
"""
import logging
from typing import List

import torch
from sentence_transformers import SentenceTransformer, util
from transformers import BitsAndBytesConfig

from uml_generator.core.data_loader import Experiment


class CodeEmbedding:
    """
    Handles the generation of code embeddings and calculation of similarity scores.

    This class uses a SentenceTransformer model with 4-bit quantization to
    efficiently compute embeddings for code snippets and diagrams.
    """

    def __init__(self, model_name):
        """
        Initializes the CodeEmbedding instance with a specified model.

        Args:
            model_name (str): The name or path of the sentence-transformer model to load.
        """
        logger = logging.getLogger(__name__)
        logger.info(f"Loading embedding model (4-bit): {model_name}")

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

    def embed(self, text: str):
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
        emb1 = self.embed(code1)
        emb2 = self.embed(code2)
        return float(util.cos_sim(emb1, emb2))

    def compute_embedding_matrix(
            self,
            experiments: list[Experiment],
            references: list[str],
    ) -> list[list[float]]:
        """
        Computes a similarity matrix between reference embeddings and generated diagrams.

        Args:
            experiments (list[Experiment]): A list of Experiment objects containing generated diagrams.
            references (list[str]): A list of reference code snippets or diagrams.

        Returns:
            list[list[float]]: A 2D list representing the similarity matrix.
        """
        generated_diagrams = [
            experiment.generated_diagram
            for experiment in experiments
        ]

        E_ref = self.model.encode(
            ref_descriptions,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        E_gen = self.model.encode(
            gen_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        S = E_ref @ E_gen.T

        return S.float().cpu().numpy()

    def compute_diag_diag_embedding_matrix(self, group: List[Experiment]):
        ref_diagrams = [exp.reference_diagram for exp in group]
        gen_diagrams = [exp.generated_diagram for exp in group]

        # Encode in batches on GPU
        E_ref = self.model.encode(
            ref_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        E_gen = self.model.encode(
            gen_diagrams,
            convert_to_tensor=True,
            show_progress_bar=False,
            normalize_embeddings=True,
        )

        # Since embeddings are normalized, cosine sim = dot product
        S = E_ref @ E_gen.T  # shape [n, n]

        return S.float().cpu().numpy()
