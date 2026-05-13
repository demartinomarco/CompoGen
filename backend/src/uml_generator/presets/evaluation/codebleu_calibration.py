from __future__ import annotations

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
from uml_generator.storage.dataset_store import get_dataset_item


def group_id_for_codebleu_calibration(experiment: Experiment) -> str:
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"codebleu_calibration__{item.dataset_name}"


def make_codebleu_calibration_preparator() -> GroupEvaluationPreparator:
    return GroupEvaluationPreparator(
        group_by=group_id_for_codebleu_calibration,
        make_config=lambda _: EvaluationConfig(),
    )


def make_codebleu_calibration_evaluator(
    *,
    spec: CalibrationMatrixSpec,
    evaluator: CodeBLEUDiagramEvaluator,
) -> Evaluator:
    def codebleu_calibration_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        group_unit = require_group_unit(unit, "codebleu_calibration_evaluator")

        references: list[str] = []
        kept_experiments: list[Experiment] = []

        for experiment in group_unit.experiments:
            item = get_dataset_item(experiment.model_config.dataset_item)
            reference = diagram_at_index(item, spec.left.index)

            if reference is None:
                continue

            references.append(reference)
            kept_experiments.append(experiment)

        return MatrixResult(
            item_names=[e.model_config.dataset_item for e in kept_experiments],
            matrix=compute_pairwise_matrix(
                generated_diagrams=[e.generated_diagram for e in kept_experiments],
                references=references,
                score_pair=evaluator.evaluate,
            ),
        )

    return codebleu_calibration_evaluator


def run_codebleu_calibration_matrix(
    *,
    dataset_name: str,
    spec: CalibrationMatrixSpec,
    evaluator: CodeBLEUDiagramEvaluator,
) -> None:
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
            evaluator=evaluator,
        ),
    )


def compute_codebleu_calibration_matrices() -> None:
    evaluator = CodeBLEUDiagramEvaluator()

    for dataset_name in dataset_names():
        for spec in make_unique_specs_for_dataset(dataset_name):
            run_codebleu_calibration_matrix(
                dataset_name=dataset_name,
                spec=spec,
                evaluator=evaluator,
            )