from dataclasses import dataclass


@dataclass(frozen=True)
class SyntaxResult:
    is_valid: bool
    errors: list[str]


@dataclass(frozen=True)
class MatrixResult:
    item_names: list[str]
    matrix: list[list[float]]


EvaluationPayload = SyntaxResult | MatrixResult
