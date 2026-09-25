from __future__ import annotations

from dataclasses import dataclass

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.presets.evaluation.embedding_common import (
    EMBEDDING_MODELS_TO_TRY,
    make_embedding_matrix_preparator,
    make_matrix_result,
    require_group_unit,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import (
    DatasetItem,
    get_dataset_item,
    get_dataset_store,
)


@dataclass(frozen=True)
class DiagramRole:
    index: int
    name: str


@dataclass(frozen=True)
class CalibrationMatrixSpec:
    left: DiagramRole
    right: DiagramRole

    @property
    def name(self) -> str:
        return f"{self.left.name}__{self.right.name}"


TEXT_ROLE_NAME = "text"


@dataclass(frozen=True)
class IntrinsicCalibrationMatrixSpec:
    """Specification text (references) vs. the diagrams at one role (generated side).

    Mirrors the generation-time intrinsic evaluation (`text_diagram` in matrix_common.py),
    where every generated diagram is compared with specification texts.
    """

    right: DiagramRole

    @property
    def name(self) -> str:
        return f"{TEXT_ROLE_NAME}__{self.right.name}"


def diagram_role_name(item: DatasetItem, diagram_index: int) -> str:
    diagram = item.diagrams[diagram_index]
    tag = diagram.tag or "diagram"

    if tag == "base":
        base_indexes = [
            idx
            for idx, candidate in enumerate(item.diagrams)
            if candidate.tag == "base"
        ]
        base_number = base_indexes.index(diagram_index)
        return f"base_{base_number:02d}"

    return f"{tag}_{diagram.version:02d}"


def diagram_at_index(item: DatasetItem, diagram_index: int) -> str | None:
    if diagram_index >= len(item.diagrams):
        return None
    return item.diagrams[diagram_index].content


def dataset_has_diagram_index(dataset_name: str, diagram_index: int) -> bool:
    return any(
        item.dataset_name == dataset_name and diagram_index < len(item.diagrams)
        for item in get_dataset_store().values()
    )


def dataset_names() -> list[str]:
    return sorted({item.dataset_name for item in get_dataset_store().values()})


def max_diagram_count_for_dataset(dataset_name: str) -> int:
    return max(
        len(item.diagrams)
        for item in get_dataset_store().values()
        if item.dataset_name == dataset_name
    )


def make_roles_for_dataset(dataset_name: str) -> list[DiagramRole]:
    example_item = next(
        item
        for item in get_dataset_store().values()
        if item.dataset_name == dataset_name
    )

    roles: list[DiagramRole] = []

    for index in range(max_diagram_count_for_dataset(dataset_name)):
        if index >= len(example_item.diagrams):
            name = f"diagram_{index:02d}"
        else:
            name = diagram_role_name(example_item, index)

        roles.append(DiagramRole(index=index, name=name))

    return roles


def make_unique_specs_for_dataset(dataset_name: str) -> list[CalibrationMatrixSpec]:
    roles = make_roles_for_dataset(dataset_name)
    specs: list[CalibrationMatrixSpec] = []

    for left_pos, left in enumerate(roles):
        for right in roles[left_pos:]:
            if not dataset_has_diagram_index(dataset_name, left.index):
                continue
            if not dataset_has_diagram_index(dataset_name, right.index):
                continue

            specs.append(CalibrationMatrixSpec(left=left, right=right))

    return specs


def make_matrix_config(embedding_model: str):
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(
            model_config=None,
            embedding_model=embedding_model,
        )

    return make_config


def group_id_for_calibration(experiment: Experiment) -> str:
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"calibration__{item.dataset_name}"


def make_matrix_preparator(embedding_model: str) -> GroupEvaluationPreparator:
    return make_embedding_matrix_preparator(
        embedding_model=embedding_model,
        group_by=group_id_for_calibration,
    )


def make_calibration_evaluator(
    *,
    spec: CalibrationMatrixSpec | IntrinsicCalibrationMatrixSpec,
    dataset_name: str,
    embedder: CodeEmbedding,
) -> Evaluator:
    if isinstance(spec, IntrinsicCalibrationMatrixSpec):
        def reference_of(item: DatasetItem) -> str | None:
            return item.specification_text
    else:
        def reference_of(item: DatasetItem) -> str | None:
            return diagram_at_index(item, spec.left.index)

    def matrix_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        group_unit = require_group_unit(unit, "matrix_evaluator")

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

        # References: ALL items in dataset providing the reference, sorted by key
        ref_entries = sorted(
            [
                (key, item) for key, item in get_dataset_store().items()
                if item.dataset_name == dataset_name
                and reference_of(item) is not None
            ],
            key=lambda kv: kv[0],
        )

        if not ref_entries:
            return MatrixResult(item_names=[], matrix=[])

        references = [reference_of(item) for _, item in ref_entries]
        ref_names = [key for key, _ in ref_entries]
        gen_names = [e.model_config.dataset_item for e in gen_experiments]

        matrix = embedder.compute_embedding_matrix(
            experiments=gen_experiments,
            references=references,
        )

        if gen_names == ref_names:
            return MatrixResult(item_names=gen_names, matrix=matrix)

        return MatrixResult(item_names=gen_names, matrix=matrix, ref_names=ref_names)

    return matrix_evaluator


def is_identity_experiment_for_dataset_and_role(
    experiment: Experiment,
    *,
    dataset_name: str,
    diagram_index: int,
) -> bool:
    item = get_dataset_item(experiment.model_config.dataset_item)

    return (
        experiment.model_config.model_host == ModelHost.IDENTITY
        and item.dataset_name == dataset_name
        and experiment.model_config.seed == diagram_index
        and diagram_index < len(item.diagrams)
    )


def run_embedding_calibration_matrix(
    *,
    dataset_name: str,
    spec: CalibrationMatrixSpec | IntrinsicCalibrationMatrixSpec,
    embedding_model: str,
    embedder: CodeEmbedding,
) -> None:
    run_evaluation(
        filter=lambda e: is_identity_experiment_for_dataset_and_role(
            e,
            dataset_name=dataset_name,
            diagram_index=spec.right.index,
        ),
        preparator=make_matrix_preparator(embedding_model),
        evaluator_name=(
            f"embedding_calibration/{dataset_name}_{spec.name}_{embedding_model.replace('/', '_')}"
        ),
        evaluator=make_calibration_evaluator(spec=spec, dataset_name=dataset_name, embedder=embedder),
    )


def make_intrinsic_specs_for_dataset(dataset_name: str) -> list[IntrinsicCalibrationMatrixSpec]:
    return [
        IntrinsicCalibrationMatrixSpec(right=role)
        for role in make_roles_for_dataset(dataset_name)
        if dataset_has_diagram_index(dataset_name, role.index)
    ]


def make_embedding_specs_for_dataset(
    dataset_name: str,
) -> list[CalibrationMatrixSpec | IntrinsicCalibrationMatrixSpec]:
    # Same-role diagram pairs are skipped: their diagonal compares a diagram with itself,
    # which says nothing about either the intrinsic or the extrinsic evaluation.
    extrinsic = [
        spec for spec in make_unique_specs_for_dataset(dataset_name)
        if spec.left != spec.right
    ]
    return make_intrinsic_specs_for_dataset(dataset_name) + extrinsic


def compute_embedding_calibration_matrices(*, intrinsic_only: bool = False) -> None:
    for embedding_model in EMBEDDING_MODELS_TO_TRY:
        embedder = CodeEmbedding(embedding_model)

        for dataset_name in dataset_names():
            specs = (
                make_intrinsic_specs_for_dataset(dataset_name)
                if intrinsic_only
                else make_embedding_specs_for_dataset(dataset_name)
            )
            for spec in specs:
                run_embedding_calibration_matrix(
                    dataset_name=dataset_name,
                    spec=spec,
                    embedding_model=embedding_model,
                    embedder=embedder,
                )
