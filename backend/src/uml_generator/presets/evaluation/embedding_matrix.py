from __future__ import annotations

from dataclasses import dataclass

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
    ReferenceSelector,
    base_reference,
    group_id_for_generated_evaluation,
    has_reference,
    is_generated_experiment,
    reference_text,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import get_dataset_item


@dataclass(frozen=True)
class MatrixSpec:
    name: str
    reference_selector: ReferenceSelector


EVALUATION_MATRIX_SPECS = [
    MatrixSpec("text_diagram", reference_text),
    MatrixSpec("diagram_base_00", base_reference(0)),
    MatrixSpec("diagram_base_01", base_reference(1)),
]


def make_matrix_evaluator(
    *,
    reference_selector: ReferenceSelector,
    embedder: CodeEmbedding,
) -> Evaluator:
    def matrix_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        group_unit = require_group_unit(unit, "matrix_evaluator")

        experiments = group_unit.experiments
        references = [
            reference_selector(get_dataset_item(e.model_config.dataset_item))
            for e in experiments
        ]

        if any(ref is None for ref in references):
            raise RuntimeError(
                "This evaluation unit contains an experiment whose dataset item "
                "does not provide the selected reference. The run filter should "
                "have removed it."
            )

        return make_matrix_result(
            embedder=embedder,
            experiments=experiments,
            references=[ref for ref in references if ref is not None],
        )

    return matrix_evaluator


def run_embedding_matrix(
    *,
    matrix_spec: MatrixSpec,
    embedding_model: str,
    embedder: CodeEmbedding,
) -> None:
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
            reference_selector=matrix_spec.reference_selector,
            embedder=embedder,
        ),
    )


def compute_embedding_matrices() -> None:
    for embedding_model in EMBEDDING_MODELS_TO_TRY:
        embedder = CodeEmbedding(embedding_model)

        for matrix_spec in EVALUATION_MATRIX_SPECS:
            run_embedding_matrix(
                matrix_spec=matrix_spec,
                embedding_model=embedding_model,
                embedder=embedder,
            )
