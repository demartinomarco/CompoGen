from __future__ import annotations

"""Module for computing graph similarity calibration masks for UML diagrams."""

from joblib import Parallel, delayed

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import PairMaskResult
from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.evalutation.graph_similarity import GraphSimilarityMask
from uml_generator.evalutation.plantuml_parser.graph import Graph
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit, GroupEvaluationUnit
from uml_generator.presets.evaluation.graph_similarity_mask import (
    parse_graph,
    sanitize_matrix,
)
from uml_generator.presets.evaluation.graph_similarity_calibration import (
    GraphSimilarityCalibrationMatrixSpec,
    dataset_names,
    diagram_at_index,
    make_unique_specs_for_dataset,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import get_dataset_item, get_dataset_store


def _compute_pair_mask(
    left_graph: Graph | None,
    right_graph: Graph | None,
    masker: GraphSimilarityMask,
    pair_key: str,
) -> tuple[str, list[list[float | None]] | None]:
    """Computes the similarity mask for a pair of graphs.

    Args:
        left_graph: The first graph to compare.
        right_graph: The second graph to compare.
        masker: The similarity masker used for computation.
        pair_key: A unique identifier for the pair of graphs.

    Returns:
        A tuple containing the pair key and the sanitized similarity matrix,
        or None if computation fails or graphs are missing.
    """
    if left_graph is None or right_graph is None:
        return pair_key, None
    try:
        mask = masker.compute_mask(first_graph=left_graph, second_graph=right_graph)
        return pair_key, sanitize_matrix(mask.float().cpu().numpy().tolist())
    except Exception as exc:
        print(f"Failed to compute mask for pair {pair_key}: {exc}")
        return pair_key, None


def group_id_for_calibration_mask(experiment: Experiment) -> str:
    """Generates a group ID for calibration mask evaluation based on the dataset name.

    Args:
        experiment: The experiment instance.

    Returns:
        A string group identifier.
    """
    item = get_dataset_item(experiment.model_config.dataset_item)
    return f"graph_similarity_calibration_mask__{item.dataset_name}"


def make_calibration_mask_config(embedding_model: str):
    """Creates a configuration factory for calibration mask evaluation.

    Args:
        embedding_model: The name of the embedding model to use for evaluation.

    Returns:
        A function that takes a list of experiments and returns an EvaluationConfig.
    """
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(model_config=None, embedding_model=embedding_model)

    return make_config


def make_calibration_mask_preparator(embedding_model: str) -> GroupEvaluationPreparator:
    """Creates a GroupEvaluationPreparator for calibration mask evaluation.

    Args:
        embedding_model: The name of the embedding model to use.

    Returns:
        A configured GroupEvaluationPreparator.
    """
    return GroupEvaluationPreparator(
        group_by=group_id_for_calibration_mask,
        make_config=make_calibration_mask_config(embedding_model),
    )


def is_identity_for_dataset_and_role(
    experiment: Experiment,
    *,
    dataset_name: str,
    diagram_index: int,
) -> bool:
    """Checks if an experiment corresponds to the identity role for a specific dataset and diagram.

    Args:
        experiment: The experiment to validate.
        dataset_name: The name of the dataset to match.
        diagram_index: The index of the diagram to match.

    Returns:
        True if the experiment is the identity for the given dataset and diagram, False otherwise.
    """
    item = get_dataset_item(experiment.model_config.dataset_item)
    return (
        experiment.model_config.model_host == ModelHost.IDENTITY
        and item.dataset_name == dataset_name
        and experiment.model_config.seed == diagram_index
        and diagram_index < len(item.diagrams)
    )


def make_calibration_mask_evaluator(
    *,
    spec: GraphSimilarityCalibrationMatrixSpec,
    masker: GraphSimilarityMask,
    n_jobs: int = -1,
) -> Evaluator:
    """Creates an evaluator that computes similarity masks against a calibration graph.

    Args:
        spec: The calibration matrix specification defining the target graph.
        masker: The GraphSimilarityMask instance used for computation.
        n_jobs: Number of parallel jobs for computation. Defaults to -1 (all CPUs).

    Returns:
        An Evaluator function that processes GroupEvaluationUnits.
    """
    def calibration_mask_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> PairMaskResult:
        """Internal evaluator that computes masks for a group of experiments.

        Args:
            _: Evaluation configuration (unused).
            unit: The evaluation unit containing the group of experiments.

        Returns:
            A PairMaskResult containing the computed similarity masks.

        Raises:
            TypeError: If the provided unit is not a GroupEvaluationUnit.
        """
        if not isinstance(unit, GroupEvaluationUnit):
            raise TypeError("calibration_mask_evaluator requires GroupEvaluationUnit")

        experiments = sorted(
            unit.experiments,
            key=lambda e: e.model_config.dataset_item,
        )

        item_names: list[str] = []
        left_graphs: list[Graph | None] = []
        right_graphs: list[Graph | None] = []

        for experiment in experiments:
            item = get_dataset_item(experiment.model_config.dataset_item)
            right_diagram = diagram_at_index(item, spec.right.index)
            if right_diagram is None:
                continue

            item_names.append(experiment.model_config.dataset_item)
            left_graphs.append(parse_graph(experiment.generated_diagram))
            right_graphs.append(parse_graph(right_diagram))

        n = len(item_names)
        pairs = [
            (i, j, f"{item_names[i]}|{item_names[j]}", left_graphs[i], right_graphs[j])
            for i in range(n)
            for j in range(n)
        ]

        results: list[tuple[str, list[list[float | None]] | None]] = Parallel(
            n_jobs=n_jobs,
            prefer="threads",
        )(
            delayed(_compute_pair_mask)(left_graph, right_graph, masker, key)
            for _, _, key, left_graph, right_graph in pairs
        )

        return PairMaskResult(
            item_names=item_names,
            masks_by_pair={k: v for k, v in results},
        )

    return calibration_mask_evaluator


def run_graph_similarity_calibration_mask(
    *,
    dataset_name: str,
    spec: GraphSimilarityCalibrationMatrixSpec,
    embedding_model: str,
    masker: GraphSimilarityMask,
) -> None:
    """Runs the evaluation process for a specific calibration mask configuration.

    Args:
        dataset_name: Name of the dataset being evaluated.
        spec: Calibration matrix specification.
        embedding_model: Name of the embedding model.
        masker: GraphSimilarityMask instance used for computation.
    """
    run_evaluation(
        filter=lambda e: is_identity_for_dataset_and_role(
            e,
            dataset_name=dataset_name,
            diagram_index=spec.left.index,
        ),
        preparator=make_calibration_mask_preparator(embedding_model),
        evaluator_name=(
            "graph_similarity_calibration_mask/"
            f"{dataset_name}_{spec.name}_{embedding_model.replace('/', '_')}"
        ),
        evaluator=make_calibration_mask_evaluator(spec=spec, masker=masker),
        skip_completed=False,
    )


def compute_graph_similarity_calibration_masks() -> None:
    """Computes calibration masks for all supported datasets using the default embedding model."""
    embedding_model = "Qwen/Qwen3-Embedding-4B"

    config = EvaluationConfig(model_config=None, embedding_model=embedding_model)
    masker = GraphSimilarityMask(config)

    for dataset_name in dataset_names():
        specs = make_unique_specs_for_dataset(dataset_name)

        for spec_index, spec in enumerate(specs, start=1):
            print(
                f"Graph similarity calibration mask: "
                f"{dataset_name} [{spec_index}/{len(specs)}] {spec.name}"
            )

            run_graph_similarity_calibration_mask(
                dataset_name=dataset_name,
                spec=spec,
                embedding_model=embedding_model,
                masker=masker,
            )
