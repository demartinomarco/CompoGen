from __future__ import annotations

from functools import lru_cache

from uml_generator.evalutation.code_embedding import CodeEmbedding


@lru_cache(maxsize=4)
def get_code_embedding(model_name: str) -> CodeEmbedding:
    if not model_name:
        raise ValueError("Embedding model name must not be empty.")

    return CodeEmbedding(model_name)
