from __future__ import annotations

import math

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.embedding_cache import get_code_embedding
from uml_generator.evalutation.graph_similarity import (
    GraphSimilarity,
    GraphSimilarityMask,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Parser


def _mask_builder(embedding_model: str) -> GraphSimilarityMask:
    return GraphSimilarityMask(
        EvaluationConfig(embedding_model=embedding_model),
        embedder=get_code_embedding(embedding_model),
    )


def compute_graph_similarity_pair(
    candidate_diagram: str,
    reference_diagram: str,
    *,
    embedding_model: str,
) -> float | None:
    candidate = PlantUMLExtractor.extract(candidate_diagram)
    reference = PlantUMLExtractor.extract(reference_diagram)

    candidate_graph = Parser(text=candidate).parse().to_graph()
    reference_graph = Parser(text=reference).parse().to_graph()

    mask = _mask_builder(embedding_model).compute_mask(
        first_graph=candidate_graph,
        second_graph=reference_graph,
    )

    score = GraphSimilarity().compute_similarity_pair(
        first_graph=candidate_graph,
        second_graph=reference_graph,
        mask_soft=mask,
    )

    if math.isnan(score):
        return None

    return float(score)
