from dataclasses import dataclass


@dataclass(frozen=True)
class SyntaxResult:
    is_valid: bool
    errors: list[str]


@dataclass(frozen=True)
class MatrixResult:
    item_names: list[str]
    matrix: list[list[float | None]]


@dataclass(frozen=True)
class MaskResult:
    masks_by_dataset_item: dict[str, list[list[float | None]]]


EvaluationPayload = SyntaxResult | MatrixResult | MaskResult
