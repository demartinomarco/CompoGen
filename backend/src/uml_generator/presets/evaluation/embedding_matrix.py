# src/uml_generator/presets/evaluation/embedding_matrix.py
"""Module for computing embedding matrices for evaluation experiments.

This module provides functionality to generate embedding matrices by comparing
generated experiments against a set of reference experiments using various
embedding models.
"""
from __future__ import annotations

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.presets.evaluation.embedding_common import (
    EMBEDDING_MODELS_TO_TRY,
    make_embedding_matrix_preparator,
    make_matrix_result,
    require_group_unit,
)
from uml_generator.presets.evaluation.evaluation_common import (
    group_id_for_generated_evaluation,
    has_reference,
    is_generated_experiment,
)
from uml_generator.presets.evaluation.matrix_common import (
    EVALUATION_MATRIX_SPECS,
    MatrixSpec,
    make_reference_list,
)
from uml_generator.runners.evaluation_runner import run_evaluation


def make_matrix_evaluator(
    *,
    matrix_spec: MatrixSpec,
    embedder: CodeEmbedding,
) -> Evaluator:
    """Creates an evaluator that computes a matrix result for a group of units.

    Args:
        matrix_spec: Specification for the evaluation matrix.
        embedder: The code embedding model to use for computations.

    Returns:
        An Evaluator function that processes an EvaluationUnit and returns a MatrixResult.
    """
    def matrix_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        """Evaluates the embedding matrix for a given unit.

        Args:
            _: The evaluation configuration (unused).
            unit: The evaluation unit to process.

        Returns:
            The resulting embedding matrix.
        """
        group_unit = require_group_unit(unit, "matrix_evaluator")

        experiments = group_unit.experiments
        references = make_reference_list(
            experiments=experiments,
            reference_selector=matrix_spec.reference_selector,
        )

        return make_matrix_result(
            embedder=embedder,
            experiments=experiments,
            references=references,
        )

    return matrix_evaluator


def run_embedding_matrix(
    *,
    matrix_spec: MatrixSpec,
    embedding_model: str,
    embedder: CodeEmbedding,
) -> None:
    """Runs the evaluation process for a specific matrix spec and embedding model.

    Args:
        matrix_spec: Specification for the evaluation matrix.
        embedding_model: Name of the embedding model being used.
        embedder: The CodeEmbedding instance for the specified model.
    """
    run_evaluation(
        filter=lambda e: (
            is_generated_experiment(e)
            and has_reference(matrix_spec.reference_selector, e)
        ),
        preparator=make_embedding_matrix_preparator(
            embedding_model=embedding_model,
            group_by=group_id_for_generated_evaluation,
        ),
        evaluator_name=f"embedding_{matrix_spec.name}/{embedding_model.replace('/', '_')}",
        evaluator=make_matrix_evaluator(
            matrix_spec=matrix_spec,
            embedder=embedder,
        ),
        skip_completed=False,
    )


def compute_embedding_matrices() -> None:
    """Computes embedding matrices for all predefined models and matrix specifications.

    Iterates through all models in EMBEDDING_MODELS_TO_TRY and all specifications
    in EVALUATION_MATRIX_SPECS to execute the embedding matrix evaluation.
    """
    for embedding_model in EMBEDDING_MODELS_TO_TRY:
        embedder = CodeEmbedding(embedding_model)

        for matrix_spec in EVALUATION_MATRIX_SPECS:
            run_embedding_matrix(
                matrix_spec=matrix_spec,
                embedding_model=embedding_model,
                embedder=embedder,
            )
