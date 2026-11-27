# src/uml_generator/presets/evaluation/codebleu_matrix.py
"""Module for computing CodeBLEU matrices for UML diagram evaluations."""

from __future__ import annotations

import functools

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.evalutation.codebleu_diagram_evaluator import (
    CodeBLEUDiagramEvaluator,
)
from uml_generator.evalutation.single_diagram import codebleu_score
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.presets.evaluation.embedding_common import require_group_unit
from uml_generator.presets.evaluation.evaluation_common import (
    group_id_for_generated_evaluation,
    has_reference,
    is_generated_experiment,
)
from uml_generator.presets.evaluation.matrix_common import (
    EVALUATION_MATRIX_SPECS,
    MatrixSpec,
    compute_pairwise_matrix,
    make_reference_list,
)
from uml_generator.runners.evaluation_runner import run_evaluation


def make_codebleu_matrix_preparator() -> GroupEvaluationPreparator:
    """Creates a preparator for grouping experiments in CodeBLEU matrix evaluation.

    Returns:
        GroupEvaluationPreparator: A preparator that groups by generated evaluation
            IDs and uses a default EvaluationConfig.
    """
    return GroupEvaluationPreparator(
        group_by=group_id_for_generated_evaluation,
        make_config=lambda _: EvaluationConfig(),
    )


def make_codebleu_matrix_evaluator(
    *,
    matrix_spec: MatrixSpec,
    evaluator: CodeBLEUDiagramEvaluator,
) -> Evaluator:
    """Creates an evaluator function for computing a CodeBLEU matrix.

    Args:
        matrix_spec: Specification for the evaluation matrix, including reference selection.
        evaluator: The CodeBLEU evaluator used to score pairs of diagrams.

    Returns:
        Evaluator: A function that computes a MatrixResult for a given EvaluationUnit.
    """
    def codebleu_matrix_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        """Computes the CodeBLEU matrix for the provided evaluation unit.

        Args:
            _: Evaluation configuration (unused).
            unit: The evaluation unit containing the group of experiments.

        Returns:
            MatrixResult: The computed pairwise matrix of CodeBLEU scores.
        """
        group_unit = require_group_unit(unit, "codebleu_matrix_evaluator")

        experiments = group_unit.experiments
        references = make_reference_list(
            experiments=experiments,
            reference_selector=matrix_spec.reference_selector,
        )
        generated_diagrams = [
            experiment.generated_diagram for experiment in experiments
        ]

        return MatrixResult(
            item_names=[
                experiment.model_config.dataset_item for experiment in experiments
            ],
            matrix=compute_pairwise_matrix(
                generated_diagrams=generated_diagrams,
                references=references,
                score_pair=functools.partial(codebleu_score, evaluator=evaluator),
            ),
        )

    return codebleu_matrix_evaluator


def run_codebleu_matrix(
    *,
    matrix_spec: MatrixSpec,
    evaluator: CodeBLEUDiagramEvaluator,
) -> None:
    """Runs the evaluation process for a specific CodeBLEU matrix specification.

    Args:
        matrix_spec: Specification for the matrix to be computed.
        evaluator: The CodeBLEU evaluator to use for scoring.
    """
    run_evaluation(
        filter=lambda e: (
            is_generated_experiment(e)
            and has_reference(matrix_spec.reference_selector, e)
        ),
        preparator=make_codebleu_matrix_preparator(),
        evaluator_name=f"codebleu_{matrix_spec.name}",
        evaluator=make_codebleu_matrix_evaluator(
            matrix_spec=matrix_spec,
            evaluator=evaluator,
        ),
        skip_completed=False,
    )


CODEBLEU_MATRIX_SPECS = [
    spec for spec in EVALUATION_MATRIX_SPECS if spec.name.startswith("diagram_base_")
]


def compute_codebleu_matrices() -> None:
    """Computes CodeBLEU matrices for all applicable matrix specifications.

    Iterates over CODEBLEU_MATRIX_SPECS and triggers the evaluation runner for each.
    """
    evaluator = CodeBLEUDiagramEvaluator()

    for matrix_spec in CODEBLEU_MATRIX_SPECS:
        run_codebleu_matrix(
            matrix_spec=matrix_spec,
            evaluator=evaluator,
        )
