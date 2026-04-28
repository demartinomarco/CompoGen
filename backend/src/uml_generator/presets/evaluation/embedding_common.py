from __future__ import annotations

from collections.abc import Callable

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.units import EvaluationUnit, GroupEvaluationUnit

EMBEDDING_MODELS_TO_TRY = [
    "Qwen/Qwen3-Embedding-4B",
    "Qwen/Qwen3-Embedding-8B",
]


def make_embedding_matrix_config(embedding_model: str):
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(
            model_config=None,
            embedding_model=embedding_model,
        )

    return make_config


def make_embedding_matrix_preparator(
    *,
    embedding_model: str,
    group_by: Callable[[Experiment], str],
) -> GroupEvaluationPreparator:
    return GroupEvaluationPreparator(
        group_by=group_by,
        make_config=make_embedding_matrix_config(embedding_model),
    )


def require_group_unit(
    unit: EvaluationUnit, evaluator_name: str
) -> GroupEvaluationUnit:
    if not isinstance(unit, GroupEvaluationUnit):
        raise TypeError(f"{evaluator_name} requires GroupEvaluationUnit")

    return unit


def make_matrix_result(
    *,
    embedder: CodeEmbedding,
    experiments: list[Experiment],
    references: list[str],
) -> MatrixResult:
    return MatrixResult(
        item_names=[e.model_config.dataset_item for e in experiments],
        matrix=embedder.compute_embedding_matrix(
            experiments=experiments,
            references=references,
        ),
    )
