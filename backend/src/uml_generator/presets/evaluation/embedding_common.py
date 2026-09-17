from __future__ import annotations

"""Common utilities and configurations for embedding-based evaluation presets."""

from collections.abc import Callable

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.units import EvaluationUnit, GroupEvaluationUnit

#: List of embedding models to be tested during evaluation.
EMBEDDING_MODELS_TO_TRY = [
    "Qwen/Qwen3-Embedding-4B",
    "Qwen/Qwen3-Embedding-8B",
]


def make_embedding_matrix_config(embedding_model: str):
    """Creates a configuration factory for embedding matrix evaluation.

    Args:
        embedding_model (str): The name of the embedding model to use.

    Returns:
        Callable[[list[Experiment]], EvaluationConfig]: A function that creates
            an EvaluationConfig for the specified embedding model.
    """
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
    """Creates a preparator for group evaluation using embeddings.

    Args:
        embedding_model (str): The name of the embedding model to use.
        group_by (Callable[[Experiment], str]): A function to group experiments.

    Returns:
        GroupEvaluationPreparator: A preparator that configures group evaluation
            with the specified embedding model and grouping logic.
    """
    return GroupEvaluationPreparator(
        group_by=group_by,
        make_config=make_embedding_matrix_config(embedding_model),
    )


def require_group_unit(
    unit: EvaluationUnit, evaluator_name: str
) -> GroupEvaluationUnit:
    """Ensures that the provided evaluation unit is a GroupEvaluationUnit.

    Args:
        unit (EvaluationUnit): The evaluation unit to verify.
        evaluator_name (str): The name of the evaluator requiring a group unit.

    Returns:
        GroupEvaluationUnit: The verified group evaluation unit.

    Raises:
        TypeError: If the unit is not an instance of GroupEvaluationUnit.
    """
    if not isinstance(unit, GroupEvaluationUnit):
        raise TypeError(f"{evaluator_name} requires GroupEvaluationUnit")

    return unit


def make_matrix_result(
    *,
    embedder: CodeEmbedding,
    experiments: list[Experiment],
    references: list[str],
) -> MatrixResult:
    """Computes an embedding matrix result for a set of experiments.

    Args:
        embedder (CodeEmbedding): The embedding provider.
        experiments (list[Experiment]): The list of experiments to evaluate.
        references (list[str]): The reference strings to compare against.

    Returns:
        MatrixResult: An object containing the embedding matrix and the names
            of the evaluated items.
    """
    return MatrixResult(
        item_names=[e.model_config.dataset_item for e in experiments],
        matrix=embedder.compute_embedding_matrix(
            experiments=experiments,
            references=references,
        ),
    )
