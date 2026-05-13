from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import torch

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MatrixResult, PairMaskResult
from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_parser.graph import Graph
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit, GroupEvaluationUnit
from uml_generator.presets.evaluation.graph_similarity_mask import (
    parse_graph,
    sanitize_matrix,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import (
    DatasetItem,
    get_dataset_item,
    get_dataset_store,
)
from uml_generator.storage.evaluation_store import load_all_evaluations

EVAL_ROOT_DIR = Path("evaluations")
CALIBRATION_MASK_EVALUATOR_PREFIX = "graph_similarity_calibration_mask/"


@dataclass(frozen=True)
class DiagramRole:
    index: int
    name: str


@dataclass(frozen=True)
class GraphSimilarityCalibrationMatrixSpec:
    left: DiagramRole
    right: DiagramRole

    @property
    def name(self) -> str:
        return f"{self.left.name}__{self.right.name}"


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


def make_unique_specs_for_dataset(
    dataset_name: str,
) -> list[GraphSimilarityCalibrationMatrixSpec]:
    """
    Build only canonical role-pair specs.

    For example, this includes:

        base_00__base_01

    but not:

        base_01__base_00

    because the latter would be the transpose-equivalent calibration matrix.
    The individual matrix is still computed fully by GraphSimilarity.
    """
    roles = make_roles_for_dataset(dataset_name)
    specs: list[GraphSimilarityCalibrationMatrixSpec] = []

    for left_pos, left in enumerate(roles):
        for right in roles[left_pos:]:
            if not dataset_has_diagram_index(dataset_name, left.index):
                continue
            if not dataset_has_diagram_index(dataset_name, right.index):
                continue

            specs.append(
                GraphSimilarityCalibrationMatrixSpec(
                    left=left,
                    right=right,
                )
            )

    return specs


def make_graph_similarity_calibration_config(embedding_model: str):
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(
            model_config=None,
            embedding_model=embedding_model,
        )

    return make_config


def group_id_for_graph_similarity_calibration(experiment: Experiment) -> str:
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"graph_similarity_calibration__{item.dataset_name}"


def make_graph_similarity_calibration_preparator(
    embedding_model: str,
) -> GroupEvaluationPreparator:
    return GroupEvaluationPreparator(
        group_by=group_id_for_graph_similarity_calibration,
        make_config=make_graph_similarity_calibration_config(embedding_model),
    )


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


def load_pair_mask_result(
    *,
    dataset_name: str,
    spec: GraphSimilarityCalibrationMatrixSpec,
    embedding_model: str,
) -> PairMaskResult | None:
    target_name = (
        f"{CALIBRATION_MASK_EVALUATOR_PREFIX}"
        f"{dataset_name}_{spec.name}_{embedding_model.replace('/', '_')}"
    )

    matching = [
        e
        for e in load_all_evaluations(EVAL_ROOT_DIR)
        if e.evaluator_name == target_name and isinstance(e.result, PairMaskResult)
    ]

    if not matching:
        return None

    return max(matching, key=lambda e: e.evaluated_at).result


def _pair_masks_from_result(
    pair_mask_result: PairMaskResult,
    item_names: list[str],
) -> dict[tuple[int, int], torch.Tensor]:
    masks_by_pair: dict[tuple[int, int], torch.Tensor] = {}

    for i, name_i in enumerate(item_names):
        for j, name_j in enumerate(item_names):
            key = f"{name_i}|{name_j}"
            mask_list = pair_mask_result.masks_by_pair.get(key)

            if mask_list is None:
                continue

            tensor = torch.tensor(mask_list, dtype=torch.float32)
            masks_by_pair[(i, j)] = tensor

    return masks_by_pair


def make_graph_similarity_calibration_evaluator(
    *,
    spec: GraphSimilarityCalibrationMatrixSpec,
    similarity: GraphSimilarity,
    pair_mask_result: PairMaskResult | None,
    n_jobs: int = -1,
) -> Evaluator:
    def graph_similarity_calibration_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        if not isinstance(unit, GroupEvaluationUnit):
            raise TypeError(
                "graph_similarity_calibration_evaluator requires GroupEvaluationUnit"
            )

        names: list[str] = []
        left_graphs: list[Graph | None] = []
        right_graphs: list[Graph] = []

        experiments = sorted(
            unit.experiments,
            key=lambda e: e.model_config.dataset_item,
        )

        for experiment in experiments:
            dataset_item_name = experiment.model_config.dataset_item
            item = get_dataset_item(dataset_item_name)

            right_diagram = diagram_at_index(item, spec.right.index)
            if right_diagram is None:
                continue

            right_graph = parse_graph(right_diagram)
            if right_graph is None:
                continue

            names.append(dataset_item_name)
            left_graphs.append(parse_graph(experiment.generated_diagram))
            right_graphs.append(right_graph)

        masks_by_pair: dict[tuple[int, int], torch.Tensor] = {}
        if pair_mask_result is not None:
            masks_by_pair = _pair_masks_from_result(pair_mask_result, names)

        matrix = similarity.compute_similarity_matrix(
            names=names,
            gen_graphs=left_graphs,
            ref_graphs=right_graphs,
            masks_by_pair=masks_by_pair,
            n_jobs=n_jobs,
        )

        return MatrixResult(
            item_names=names,
            matrix=sanitize_matrix(matrix),
        )

    return graph_similarity_calibration_evaluator


def run_graph_similarity_calibration_matrix(
    *,
    dataset_name: str,
    spec: GraphSimilarityCalibrationMatrixSpec,
    embedding_model: str,
    similarity: GraphSimilarity,
    pair_mask_result: PairMaskResult | None,
) -> None:
    run_evaluation(
        filter=lambda e: is_identity_experiment_for_dataset_and_role(
            e,
            dataset_name=dataset_name,
            diagram_index=spec.left.index,
        ),
        preparator=make_graph_similarity_calibration_preparator(embedding_model),
        evaluator_name=(
            "graph_similarity_calibration/"
            f"{dataset_name}_{spec.name}_{embedding_model.replace('/', '_')}"
        ),
        evaluator=make_graph_similarity_calibration_evaluator(
            spec=spec,
            similarity=similarity,
            pair_mask_result=pair_mask_result,
        ),
        skip_completed=False,
    )


def compute_graph_similarity_calibration_matrices() -> None:
    embedding_model = "Qwen/Qwen3-Embedding-4B"

    similarity = GraphSimilarity()

    for dataset_name in dataset_names():
        specs = make_unique_specs_for_dataset(dataset_name)

        for spec_index, spec in enumerate(specs, start=1):
            print(
                f"Graph similarity calibration: "
                f"{dataset_name} [{spec_index}/{len(specs)}] {spec.name}"
            )

            pair_mask_result = load_pair_mask_result(
                dataset_name=dataset_name,
                spec=spec,
                embedding_model=embedding_model,
            )

            if pair_mask_result is None:
                print(
                    f"  Warning: no stored mask found for {dataset_name} {spec.name}, "
                    "running without masks (similarity scores will be unreliable)"
                )

            run_graph_similarity_calibration_matrix(
                dataset_name=dataset_name,
                spec=spec,
                embedding_model=embedding_model,
                similarity=similarity,
                pair_mask_result=pair_mask_result,
            )
