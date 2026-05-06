from __future__ import annotations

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
    return [
        [
            score_pair(generated_diagram, reference)
            for generated_diagram in generated_diagrams
        ]
        for reference in references
    ]
