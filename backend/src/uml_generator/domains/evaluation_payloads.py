"""Module defining the payloads used for evaluation in the UML generator.

This module contains data structures for various evaluation results, including
syntax validation, matrix-based evaluations, masking results, and LLM binary decisions.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SyntaxResult:
    """Result of a syntax validation check.

    Attributes:
        is_valid: Whether the syntax is valid.
        errors: A list of error messages if the syntax is invalid.
    """
    is_valid: bool
    errors: list[str]


@dataclass(frozen=True)
class MatrixResult:
    """Result of a matrix-based evaluation.

    Attributes:
        item_names: The names of the items evaluated in the matrix.
        matrix: The evaluation matrix containing float values or None.
        ref_names: Optional reference names associated with the matrix.
    """
    item_names: list[str]
    matrix: list[list[float | None]]
    ref_names: list[str] | None = None


@dataclass(frozen=True)
class MaskResult:
    """Result of a masking evaluation.

    Attributes:
        masks_by_dataset_item: A mapping from dataset item identifiers to their
            respective masking matrices.
    """
    masks_by_dataset_item: dict[str, list[list[float | None]]]


@dataclass(frozen=True)
class PairMaskResult:
    """Result of a pair-wise masking evaluation.

    Attributes:
        item_names: The names of the items involved in the pairing.
        masks_by_pair: A mapping from pair identifiers to their masking matrices,
            which may be None.
    """
    item_names: list[str]
    masks_by_pair: dict[str, list[list[float | None]] | None]


@dataclass(frozen=True)
class LLMBinaryResult:
    """Result of a binary decision made by an LLM.

    Attributes:
        eval_type: The type of evaluation performed.
        reference_id: An optional identifier for the reference used in the evaluation.
        decision: The binary decision result, if applicable.
        raw_response: The original response text from the LLM.
        prompt: The prompt provided to the LLM.
    """
    eval_type: str
    reference_id: str | None
    decision: bool | None
    raw_response: str
    prompt: str


EvaluationPayload = SyntaxResult | MatrixResult | MaskResult | PairMaskResult | LLMBinaryResult
"""
