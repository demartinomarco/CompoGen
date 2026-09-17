from __future__ import annotations

"""Calibration of embedding similarity thresholds for UML diagrams."""

import math
from collections.abc import Callable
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
from uml_generator.presets.evaluation.utils import (
    CalibrationFoldResult,
    LabeledScore,
    evaluate_threshold,
    find_optimal_threshold,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import (
    DatasetItem,
    get_dataset_item,
    get_dataset_store,
)


@dataclass(frozen=True)
class DiagramRole:
    """Represents a specific role (index and name) of a diagram within a dataset item.

    Attributes:
        index: The index of the diagram in the item's diagrams list.
        name: A human-readable name for the role.
    """
    index: int
    name: str


@dataclass(frozen=True)
class CalibrationMatrixSpec:
    """Specifies a pair of diagram roles for computing a calibration similarity matrix.

    Attributes:
        left: The role of the reference diagram.
        right: The role of the generated diagram.
    """
    left: DiagramRole
    right: DiagramRole

    @property
    def name(self) -> str:
        """Returns a unique identifier for this specification.

        Returns:
            A string combining the left and right role names.
        """
        return f"{self.left.name}__{self.right.name}"


def diagram_role_name(item: DatasetItem, diagram_index: int) -> str:
    """Generates a human-readable name for a diagram at a given index.

    Args:
        item: The dataset item containing the diagrams.
        diagram_index: The index of the diagram to name.

    Returns:
        A string identifying the role, e.g., "base_00" or "tag_01".
    """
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
    """Retrieves the content of a diagram at a specific index.

    Args:
        item: The dataset item.
        diagram_index: The index of the diagram to retrieve.

    Returns:
        The diagram content if it exists, otherwise None.
    """
    if diagram_index >= len(item.diagrams):
        return None
    return item.diagrams[diagram_index].content


def dataset_has_diagram_index(dataset_name: str, diagram_index: int) -> bool:
    """Checks if any item in a dataset contains a diagram at the specified index.

    Args:
        dataset_name: The name of the dataset to check.
        diagram_index: The index to verify.

    Returns:
        True if at least one item in the dataset has a diagram at that index.
    """
    return any(
        item.dataset_name == dataset_name and diagram_index < len(item.diagrams)
        for item in get_dataset_store().values()
    )


def dataset_names() -> list[str]:
    """Returns a sorted list of all dataset names available in the store.

    Returns:
        A sorted list of dataset names.
    """
    return sorted({item.dataset_name for item in get_dataset_store().values()})


def max_diagram_count_for_dataset(dataset_name: str) -> int:
    """Determines the maximum number of diagrams present in any item of a dataset.

    Args:
        dataset_name: The name of the dataset.

    Returns:
        The maximum count of diagrams found in the dataset.
    """
    return max(
        len(item.diagrams)
        for item in get_dataset_store().values()
        if item.dataset_name == dataset_name
    )


def make_roles_for_dataset(dataset_name: str) -> list[DiagramRole]:
    """Creates a list of DiagramRole objects for all possible diagram indices in a dataset.

    Args:
        dataset_name: The name of the dataset.

    Returns:
        A list of DiagramRole objects covering the full range of indices.
    """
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
    """Generates all unique pairs of DiagramRole for a dataset.

    Args:
        dataset_name: The name of the dataset.

    Returns:
        A list of CalibrationMatrixSpec for all valid role pairs.
    """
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
    """Creates a configuration factory for matrix evaluation.

    Args:
        embedding_model: The name of the embedding model to use.

    Returns:
        A function that returns an EvaluationConfig.
    """
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(
            model_config=None,
            embedding_model=embedding_model,
        )

    return make_config


def group_id_for_calibration(experiment: Experiment) -> str:
    """Generates a group identifier for calibration based on the dataset name.

    Args:
        experiment: The experiment to group.

    Returns:
        A group ID string.
    """
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"calibration__{item.dataset_name}"


def make_matrix_preparator(embedding_model: str) -> GroupEvaluationPreparator:
    """Returns a GroupEvaluationPreparator for embedding matrices.

    Args:
        embedding_model: The embedding model to use.

    Returns:
        A preparator configured for calibration grouping.
    """
    return make_embedding_matrix_preparator(
        embedding_model=embedding_model,
        group_by=group_id_for_calibration,
    )


def make_calibration_evaluator(
    *,
    spec: CalibrationMatrixSpec,
    dataset_name: str,
    embedder: CodeEmbedding,
) -> Evaluator:
    """Creates an Evaluator that computes a similarity matrix between diagrams.

    Args:
        spec: The role specification for the matrix.
        dataset_name: The name of the dataset.
        embedder: The embedding utility.

    Returns:
        An Evaluator function that produces a MatrixResult.
    """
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
    """Checks if an experiment is an identity experiment for a specific role.

    Args:
        experiment: The experiment to check.
        dataset_name: The name of the dataset.
        diagram_index: The index of the diagram role.

    Returns:
        True if the experiment is the identity for the specified dataset and role.
    """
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
    spec: CalibrationMatrixSpec,
    embedding_model: str,
    embedder: CodeEmbedding,
) -> None:
    """Runs the evaluation process for a specific calibration matrix.

    Args:
        dataset_name: The name of the dataset.
        spec: The role specification.
        embedding_model: The embedding model name.
        embedder: The embedding utility.
    """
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


def compute_embedding_calibration_matrices() -> None:
    """Computes calibration matrices for all supported models and datasets."""
    for embedding_model in EMBEDDING_MODELS_TO_TRY:
        embedder = CodeEmbedding(embedding_model)

        for dataset_name in dataset_names():
            for spec in make_unique_specs_for_dataset(dataset_name):
                run_embedding_calibration_matrix(
                    dataset_name=dataset_name,
                    spec=spec,
                    embedding_model=embedding_model,
                    embedder=embedder,
                )


def _extract_embedding_labeled_scores(
    items: list[DatasetItem],
    *,
    spec: CalibrationMatrixSpec,
    embedder: CodeEmbedding,
) -> list[LabeledScore]:
    """Compute pairwise embedding similarity scores for *items* and label them.

    Entry (i, j) of the n×n similarity matrix is labelled correct when i == j
    (same dataset item on both sides) and incorrect otherwise.
    Items missing either diagram role are silently skipped.

    Args:
        items: The list of dataset items to process.
        spec: The role specification.
        embedder: The embedding utility.

    Returns:
        A list of LabeledScore objects containing similarity scores and correctness.
    """
    left_diagrams: list[str] = []
    right_diagrams: list[str] = []

    for item in items:
        left = diagram_at_index(item, spec.left.index)
        right = diagram_at_index(item, spec.right.index)

        if left is None or right is None:
            continue

        left_diagrams.append(left)
        right_diagrams.append(right)

    if not left_diagrams:
        return []

    # matrix[i][j] = cos_sim(left_i, right_j)
    left_embeddings = embedder.model.encode(
        left_diagrams,
        convert_to_tensor=True,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    right_embeddings = embedder.model.encode(
        right_diagrams,
        convert_to_tensor=True,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    sim_matrix: list[list[float]] = (
        (left_embeddings @ right_embeddings.T).float().cpu().numpy().tolist()
    )

    n = len(left_diagrams)
    return [
        LabeledScore(score=sim_matrix[i][j], is_correct=(i == j))
        for i in range(n)
        for j in range(n)
        if not math.isnan(sim_matrix[i][j])
    ]


def make_embedding_calibration_fold_fn(
    spec: CalibrationMatrixSpec,
    embedder: CodeEmbedding,
) -> Callable[[list[DatasetItem], list[DatasetItem]], CalibrationFoldResult]:
    """Return a calibration fold function compatible with ``@k_fold_cross_validation``.

    The returned function computes the accuracy-maximising embedding similarity
    threshold from *train_data* and evaluates it on *test_data*.

    Typical usage::

        fold_fn = make_embedding_calibration_fold_fn(spec, embedder)
        cv_calibrate = k_fold_cross_validation(k=5)(fold_fn)
        result = cv_calibrate(dataset_items, return_fold_data=True)

    Args:
        spec: The role specification.
        embedder: The embedding utility.

    Returns:
        A function that takes train and test data and returns a CalibrationFoldResult.
    """

    def calibration_fold(
        train_data: list[DatasetItem],
        test_data: list[DatasetItem],
    ) -> CalibrationFoldResult:
        train_scores = _extract_embedding_labeled_scores(
            train_data, spec=spec, embedder=embedder
        )
        threshold = find_optimal_threshold(train_scores)

        test_scores = _extract_embedding_labeled_scores(
            test_data, spec=spec, embedder=embedder
        )
        test_result = evaluate_threshold(threshold, test_scores)

        return CalibrationFoldResult(threshold=threshold, test_result=test_result)

    return calibration_fold
