from __future__ import annotations

"""Module for evaluating graph similarity of generated UML diagrams.

This module provides functionality to run graph similarity evaluations based on
pre-defined specifications, using mask results and reference diagrams to compute
similarity scores.
"""

from dataclasses import dataclass
from pathlib import Path

import torch

from uml_generator.domains.evaluation_models import EvaluationConfig, EvaluationResult
from uml_generator.domains.evaluation_payloads import MaskResult, MatrixResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.preparators import GroupEvaluationPreparator
from uml_generator.evalutation.types import Evaluator
from uml_generator.evalutation.units import EvaluationUnit, GroupEvaluationUnit
from uml_generator.presets.evaluation.evaluation_common import (
    ReferenceSelector,
    base_reference,
    group_id_for_generated_evaluation,
    has_reference,
    is_generated_experiment,
)
from uml_generator.presets.evaluation.graph_similarity_mask import (
    parse_graph,
    sanitize_matrix,
)
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import get_dataset_item
from uml_generator.storage.evaluation_store import load_all_evaluations

EVAL_ROOT_DIR = Path("evaluations")
MASK_EVALUATOR_PREFIX = "graph_similarity_mask_diagram"


@dataclass(frozen=True)
class GraphSimilaritySpec:
    """Specification for a graph similarity evaluation.

    Attributes:
        name: Unique name for the similarity specification.
        reference_selector: Selector used to find the reference diagram for a dataset item.
    """
    name: str
    reference_selector: ReferenceSelector

    @property
    def mask_evaluator_name_prefix(self) -> str:
        """Returns the prefix used for the corresponding mask evaluator.

        Returns:
            The mask evaluator name prefix.
        """
        return f"graph_similarity_mask_{self.name}"


GRAPH_SIMILARITY_SPECS = [
    GraphSimilaritySpec("diagram_base_00", base_reference(0)),
    GraphSimilaritySpec("diagram_base_01", base_reference(1)),
]


def make_graph_similarity_config(_: list[Experiment]) -> EvaluationConfig:
    """Creates an evaluation configuration for graph similarity.

    Args:
        _: A list of experiments (unused).

    Returns:
        An EvaluationConfig instance.
    """
    return EvaluationConfig(model_config=None)


graph_similarity_preparator = GroupEvaluationPreparator(
    group_by=group_id_for_generated_evaluation,
    make_config=make_graph_similarity_config,
)


def load_graph_similarity_masks() -> list[EvaluationResult]:
    """Loads all available graph similarity mask evaluation results.

    Returns:
        A list of EvaluationResult objects containing MaskResult payloads.
    """
    return [
        result
        for result in load_all_evaluations(EVAL_ROOT_DIR)
        if result.evaluator_name.startswith(MASK_EVALUATOR_PREFIX)
        and isinstance(result.result, MaskResult)
    ]


def find_mask_result(
    *,
    masks: list[EvaluationResult],
    evaluator_name_prefix: str,
    experiment_group_id: str,
) -> EvaluationResult | None:
    """Finds the most recent mask result matching the given criteria.

    Args:
        masks: List of available mask evaluation results.
        evaluator_name_prefix: The prefix of the evaluator name to match.
        experiment_group_id: The group ID of the experiment.

    Returns:
        The most recent matching EvaluationResult, or None if no match is found.
    """
    matching = [
        result
        for result in masks
        if result.evaluator_name.startswith(evaluator_name_prefix)
        and result.experiment_group_id == experiment_group_id
        and isinstance(result.result, MaskResult)
    ]

    if not matching:
        return None

    return max(matching, key=lambda result: result.evaluated_at)


def mask_tensor(mask: list[list[float | None]] | None) -> torch.Tensor | None:
    """Converts a mask list to a PyTorch tensor if it is valid.

    Args:
        mask: A 2D list of floats or None representing the mask.

    Returns:
        A float32 torch.Tensor if the mask is valid and contains no None values;
        otherwise, None.
    """
    if mask is None:
        return None

    if mask == [[None]]:
        return None

    if any(any(value is None for value in row) for row in mask):
        return None

    return torch.tensor(mask, dtype=torch.float32)


def make_graph_similarity_evaluator(
    *,
    spec: GraphSimilaritySpec,
    similarity: GraphSimilarity,
    masks: list[EvaluationResult],
) -> Evaluator:
    """Creates an evaluator function for graph similarity.

    Args:
        spec: The similarity specification.
        similarity: The graph similarity implementation.
        masks: A list of available mask evaluation results.

    Returns:
        An Evaluator function that computes similarity for a GroupEvaluationUnit.
    """
    def graph_similarity_evaluator(
        _: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MatrixResult:
        if not isinstance(unit, GroupEvaluationUnit):
            raise TypeError("graph_similarity_evaluator requires GroupEvaluationUnit")

        mask_evaluation = find_mask_result(
            masks=masks,
            evaluator_name_prefix=spec.mask_evaluator_name_prefix,
            experiment_group_id=unit.group_id(),
        )

        names: list[str] = []
        gen_graphs = []
        ref_graphs = []
        masks_by_pair: dict[tuple[int, int], torch.Tensor] = {}

        for experiment in unit.experiments:
            dataset_item_name = experiment.model_config.dataset_item
            item = get_dataset_item(dataset_item_name)
            reference = spec.reference_selector(item)

            if reference is None:
                continue

            pair_index = len(names)

            names.append(dataset_item_name)
            gen_graphs.append(parse_graph(experiment.generated_diagram))
            ref_graphs.append(parse_graph(reference))

            if mask_evaluation is None or not isinstance(
                mask_evaluation.result, MaskResult
            ):
                continue

            mask = mask_evaluation.result.masks_by_dataset_item.get(dataset_item_name)
            tensor = mask_tensor(mask)

            if tensor is not None:
                masks_by_pair[(pair_index, pair_index)] = tensor

        scores = similarity.compute_similarity_diagonal(
            names=names,
            gen_graphs=gen_graphs,
            ref_graphs=ref_graphs,
            masks_by_pair=masks_by_pair,
        )

        return MatrixResult(
            item_names=names,
            matrix=sanitize_matrix([[score] for score in scores]),
        )

    return graph_similarity_evaluator


def run_graph_similarity_for_spec(
    *,
    spec: GraphSimilaritySpec,
    masks: list[EvaluationResult],
) -> None:
    """Runs the graph similarity evaluation for a specific specification.

    Args:
        spec: The similarity specification to use.
        masks: A list of available mask evaluation results.
    """
    run_evaluation(
        filter=lambda e: (
            is_generated_experiment(e) and has_reference(spec.reference_selector, e)
        ),
        preparator=graph_similarity_preparator,
        evaluator_name=f"graph_similarity_{spec.name}",
        evaluator=make_graph_similarity_evaluator(
            spec=spec,
            similarity=GraphSimilarity(),
            masks=masks,
        ),
        skip_completed=False,
        n_jobs=-1,
    )


def run_graph_similarity() -> None:
    """Runs graph similarity evaluations for all defined specifications.
    """
    masks = load_graph_similarity_masks()

    for spec in GRAPH_SIMILARITY_SPECS:
        run_graph_similarity_for_spec(
            spec=spec,
            masks=masks,
        )
