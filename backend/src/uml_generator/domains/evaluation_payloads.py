from dataclasses import dataclass


@dataclass(frozen=True)
class SyntaxResult:
    is_valid: bool
    errors: list[str]


@dataclass(frozen=True)
class MatrixResult:
    item_names: list[str]
    matrix: list[list[float | None]]
    ref_names: list[str] | None = None


@dataclass(frozen=True)
class MaskResult:
    masks_by_dataset_item: dict[str, list[list[float | None]]]


@dataclass(frozen=True)
class PairMaskResult:
    item_names: list[str]
    masks_by_pair: dict[str, list[list[float | None]] | None]


@dataclass(frozen=True)
class LLMBinaryResult:
    eval_type: str
    reference_id: str | None
    decision: bool | None
    raw_response: str
    prompt: str


EvaluationPayload = SyntaxResult | MatrixResult | MaskResult | PairMaskResult | LLMBinaryResult
