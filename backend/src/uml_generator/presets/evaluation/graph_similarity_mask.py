# uml_generator/presets/evaluation/graph_similarity_mask.py
"""Module for computing graph similarity masks for UML diagram evaluation."""

from __future__ import annotations
import math
from dataclasses import dataclass
from joblib import Parallel, delayed

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import MaskResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.graph_similarity import GraphSimilarityMask
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Parser, ParserError
from uml_generator.evalutation.plantuml_parser.graph import Graph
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
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import get_dataset_item


@dataclass(frozen=True)
class MaskSpec:
    """Specification for a graph similarity mask.

    Attributes:
        name: The identifier for the mask.
        reference_selector: Selector used to find the reference diagram.
    """
    name: str
    reference_selector: ReferenceSelector


GRAPH_SIMILARITY_MASK_SPECS = [
    MaskSpec("diagram_base_00", base_reference(0)),
    MaskSpec("diagram_base_01", base_reference(1)),
]


def sanitize_matrix(matrix: list[list[float]]) -> list[list[float | None]]:
    """Replaces NaN values in a matrix with None for JSON compatibility.

    Args:
        matrix: A 2D list of floats containing potential NaN values.

    Returns:
        A 2D list where NaN values are replaced by None.
    """
    return [
        [None if isinstance(x, float) and math.isnan(x) else x for x in row]
        for row in matrix
    ]


def make_mask_config(embedding_model: str):
    """Creates a configuration factory for mask evaluation.

    Args:
        embedding_model: The name of the embedding model to use.

    Returns:
        A function that takes a list of experiments and returns an EvaluationConfig.
    """
    def make_config(_: list[Experiment]) -> EvaluationConfig:
        return EvaluationConfig(
            model_config=None,
            embedding_model=embedding_model,
        )

    return make_config


def make_mask_preparator(embedding_model: str) -> GroupEvaluationPreparator:
    """Creates a preparator for grouping experiments for mask evaluation.

    Args:
        embedding_model: The name of the embedding model to use.

    Returns:
        A GroupEvaluationPreparator configured for mask evaluation.
    """
    return GroupEvaluationPreparator(
        group_by=group_id_for_generated_evaluation,
        make_config=make_mask_config(embedding_model),
    )


def parse_graph(text: str) -> Graph | None:
    """Extracts and parses a PlantUML graph from text.

    Args:
        text: The text potentially containing PlantUML code.

    Returns:
        The parsed Graph object if successful, otherwise None.
    """
    try:
        plantuml = PlantUMLExtractor.extract(text)
        return Parser(text=plantuml).parse().to_graph()
    except ParserError:
        return None
    except Exception as exc:
        print(f"Failed to parse graph: {exc}")
        return None


def _compute_mask_for_experiment(
    experiment: Experiment,
    reference_selector: ReferenceSelector,
    masker: GraphSimilarityMask,
) -> tuple[str, list[list[float | None]] | None]:
    """Compute the similarity mask for a single experiment.

    Args:
        experiment: The experiment to compute the mask for.
        reference_selector: Selector to identify the reference diagram.
        masker: The GraphSimilarityMask instance used for computation.

    Returns:
        A tuple containing the dataset item name and the similarity matrix (or None).
    """
    dataset_item = get_dataset_item(experiment.dataset_item_id)
    if dataset_item is None:
        return experiment.dataset_item_name, None

    ref_experiment = reference_selector.select(experiment)
    if ref_experiment is None:
        return experiment.dataset_item_name, None

    ref_text = ref_experiment.generated_text
    exp_text = experiment.generated_text

    ref_graph = parse_graph(ref_text)
    exp_graph = parse_graph(exp_text)

    if ref_graph is None or exp_graph is None:
        return experiment.dataset_item_name, None

    mask_list = masker.compute_mask(ref_graph, exp_graph)
    return dataset_item_name, sanitize_matrix(mask_list)


def make_mask_evaluator(
    masker: GraphSimilarityMask,
    reference_selector: ReferenceSelector,
    n_jobs: int = -1,
) -> Evaluator:
    """Creates an evaluator that computes masks for a group of experiments.

    Args:
        masker: The GraphSimilarityMask instance used for computation.
        reference_selector: Selector to identify the reference diagram.
        n_jobs: Number of jobs for parallel execution. Defaults to -1 (all CPUs).

    Returns:
        An Evaluator function that processes GroupEvaluationUnits.
    """
    def mask_evaluator(
        config: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> MaskResult:
        if not isinstance(unit, GroupEvaluationUnit):
            raise TypeError("mask_evaluator requires GroupEvaluationUnit")

        results: list[tuple[str, list[list[float | None]] | None]] = Parallel(
            n_jobs=n_jobs,
            prefer="threads",
        )(
            delayed(_compute_mask_for_experiment)(experiment, reference_selector, masker)
            for experiment in unit.experiments
        )

        return MaskResult(
            masks_by_dataset_item={
                name: mask
                for name, mask in results
                if mask is not None
            }
        )

    return mask_evaluator


def run_graph_similarity_mask(
    mask_spec: MaskSpec,
    embedding_model: str,
) -> None:
    """Runs the graph similarity mask evaluation for a specific specification.

    Args:
        mask_spec: The specification defining the mask name and reference selector.
        embedding_model: The embedding model to use for similarity computation.
    """
    config = EvaluationConfig(
        model_config=None,
        embedding_model=embedding_model,
    )

    masker = GraphSimilarityMask(config)

    run_evaluation(
        filter=lambda e: (
            is_generated_experiment(e)
            and has_reference(mask_spec.reference_selector, e)
        ),
        preparator=make_mask_preparator(embedding_model),
        evaluator_name=(
            f"graph_similarity_mask_{mask_spec.name}/"
            f"{embedding_model.replace('/', '_')}"
        ),
        evaluator=make_mask_evaluator(
            masker=masker,
            reference_selector=mask_spec.reference_selector,
        ),
        skip_completed=False,
    )


def compute_graph_similarity_masks() -> None:
    """Computes graph similarity masks for all predefined specifications."""
    for mask_spec in GRAPH_SIMILARITY_MASK_SPECS:
        run_graph_similarity_mask(
            mask_spec=mask_spec,
            embedding_model="Qwen/Qwen3-Embedding-4B",
        )
