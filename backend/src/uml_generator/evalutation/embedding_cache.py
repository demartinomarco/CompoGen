from __future__ import annotations

"""Module providing a cached interface for retrieving code embedding models."""

from functools import lru_cache

from uml_generator.evalutation.code_embedding import CodeEmbedding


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

    return CodeEmbedding(model_name)
