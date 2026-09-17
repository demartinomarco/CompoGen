from __future__ import annotations

"""Common utilities for generating evaluation matrices for UML diagrams.

This module provides structures and functions to handle reference selection
and the computation of pairwise score matrices between generated diagrams
and ground-truth references.
"""

from dataclasses import dataclass
from typing import Callable

from uml_generator.domains.models import Experiment
from uml_generator.presets.evaluation.evaluation_common import (
    ReferenceSelector,
    base_reference,
    reference_text,
)
from uml_generator.storage.dataset_store import get_dataset_item


@dataclass(frozen=True)
class MatrixSpec:
    """Specification for an evaluation matrix.

    Attributes:
        name: A unique identifier for the matrix.
        reference_selector: A callable used to extract the reference from a dataset item.
    """
    name: str
    reference_selector: ReferenceSelector


EVALUATION_MATRIX_SPECS = [
    MatrixSpec("text_diagram", reference_text),
    MatrixSpec("diagram_base_00", base_reference(0)),
    MatrixSpec("diagram_base_01", base_reference(1)),
]


def make_reference_list(
    *,
    experiments: list[Experiment],
    reference_selector: ReferenceSelector,
) -> list[str]:
    """Extracts a list of references for a given set of experiments.

    Args:
        experiments: A list of experiments to retrieve references for.
        reference_selector: The selector used to pick the reference from the dataset item.

    Returns:
        A list of extracted reference strings.

    Raises:
        RuntimeError: If any experiment's dataset item does not contain the requested reference.
    """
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

    return [ref for ref in references if ref is not None]


def compute_pairwise_matrix(
    *,
    generated_diagrams: list[str],
    references: list[str],
    score_pair: Callable[[str, str], float | None],
) -> list[list[float | None]]:
    """Computes a matrix of pairwise scores between generated diagrams and references.

    Args:
        generated_diagrams: A list of diagrams produced by the models.
        references: A list of ground-truth reference diagrams.
        score_pair: A function that computes a score for a (generated, reference) pair.

    Returns:
        A 2D list where the outer list represents references and the inner list
        represents the scores for each generated diagram against that reference.
    """
    return [
        [
            score_pair(generated_diagram, reference)
            for generated_diagram in generated_diagrams
        ]
        for reference in references
    ]
