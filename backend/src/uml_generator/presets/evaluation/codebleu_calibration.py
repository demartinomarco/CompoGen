from __future__ import annotations

"""Calibration utilities for CodeBLEU evaluation of UML diagrams."""

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.codebleu_diagram_evaluator import CodeBLEUDiagramEvaluator
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.presets.evaluation.embedding_calibration import (
    CalibrationMatrixSpec,
    dataset_names,
    diagram_at_index,
    is_identity_experiment_for_dataset_and_role,
    make_unique_specs_for_dataset,
)
from uml_generator.presets.evaluation.embedding_common import require_group_unit
from uml_generator.presets.evaluation.matrix_common import compute_pairwise_matrix
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import get_dataset_item, get_dataset_store


def group_id_for_codebleu_calibration(experiment: Experiment) -> str:
    """Generates a group ID for CodeBLEU calibration based on the dataset name.

    Args:
        experiment: The experiment to extract dataset information from.

    Returns:
        A string identifier for the calibration group.
    """
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"codebleu_calibration__{item.dataset_name}"


def make_codebleu_calibration_preparator() -> GroupEvaluationPreparator:
    """Creates a GroupEvaluationPreparator for CodeBLEU calibration.

    Returns:
        A preparator that groups experiments by dataset for calibration.
    """
    return GroupEvaluationPreparator(
        group_by=group_id_for_codebleu_calibration,
        make_config=lambda _: EvaluationConfig(),
    )


def make_codebleu_calibration_evaluator(
    *,
    spec: CalibrationMatrixSpec,
    dataset_name: str,
    evaluator: CodeBLEUDiagramEvaluator,
) -> Evaluator:
    """Creates a specialized evaluator for CodeBLEU calibration matrices.

    Args:
        spec: Specification for the calibration matrix (indices of diagrams).
        dataset_name: Name of the dataset being calibrated.
        evaluator: The CodeBLEUDiagramEvaluator used for scoring.

    Returns:
        An Evaluator function that computes the pairwise calibration matrix.
    """
    def codebleu_calibration_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        """Computes a pairwise matrix of CodeBLEU scores between generated and reference diagrams.

        Args:
            _: Evaluation configuration (unused).
            unit: The evaluation unit containing the grouped experiments.

        Returns:
            A MatrixResult containing the computed score matrix and associated names.
        """
        group_unit = require_group_unit(unit, "codebleu_calibration_evaluator")

        # Generated: experiments at spec.right.index, sorted by item key for alignment
        gen_experiments: list[Experiment] = sorted(
            [
                e for e in group_unit.experiments
                if diagram_at_index(
                    get_dataset_item(e.model_config.dataset_item), spec.right.index
                ) is not None
            ],
            key=lambda e: e.model_config.dataset_item,
        )

        if not gen_experiments:
            return MatrixResult(item_names=[], matrix=[])

        # References: ALL items in dataset with spec.left.index, sorted by key
        ref_entries = sorted(
            [
                (key, item) for key, item in get_dataset_store().items()
                if item.dataset_name == dataset_name
                and diagram_at_index(item, spec.left.index) is not None
            ],
            key=lambda kv: kv[0],
        )

        if not ref_entries:
            return MatrixResult(item_names=[], matrix=[])

        references = [diagram_at_index(item, spec.left.index) for _, item in ref_entries]
        ref_names = [key for key, _ in ref_entries]
        gen_names = [e.model_config.dataset_item for e in gen_experiments]
        matrix = compute_pairwise_matrix(
            generated_diagrams=[e.generated_diagram for e in gen_experiments],
            references=references,
            score_pair=evaluator.evaluate,
        )

        if gen_names == ref_names:
            return MatrixResult(item_names=gen_names, matrix=matrix)

        return MatrixResult(item_names=gen_names, matrix=matrix, ref_names=ref_names)

    return codebleu_calibration_evaluator


def run_codebleu_calibration_matrix(
    *,
    dataset_name: str,
    spec: CalibrationMatrixSpec,
    evaluator: CodeBLEUDiagramEvaluator,
) -> None:
    """Executes the evaluation run for a single CodeBLEU calibration matrix.

    Args:
        dataset_name: The dataset to process.
        spec: The calibration specification.
        evaluator: The CodeBLEU evaluator instance.
    """
    run_evaluation(
        filter=lambda e: is_identity_experiment_for_dataset_and_role(
            e,
            dataset_name=dataset_name,
            diagram_index=spec.right.index,
        ),
        preparator=make_codebleu_calibration_preparator(),
        evaluator_name=f"codebleu_calibration/{dataset_name}_{spec.name}",
        evaluator=make_codebleu_calibration_evaluator(
            spec=spec,
            dataset_name=dataset_name,
            evaluator=evaluator,
        ),
    )


def compute_codebleu_calibration_matrices() -> None:
    """Computes calibration matrices for all supported datasets and specifications."""
    evaluator = CodeBLEUDiagramEvaluator()

    for dataset_name in dataset_names():
        for spec in make_unique_specs_for_dataset(dataset_name):
            run_codebleu_calibration_matrix(
                dataset_name=dataset_name,
                spec=spec,
                evaluator=evaluator,
            )
