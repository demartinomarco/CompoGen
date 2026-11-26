"""Evaluation contracts: the 8 metrics of PLAN §2.5, requests and per-metric reports."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import Field, model_validator

from uml_generator.domains.contracts.common import CalibrationBackend, ContractModel


class MetricFamily(str, Enum):
    SYNTACTIC = "syntactic"
    SEMANTIC = "semantic"
    STRUCTURAL = "structural"


class MetricMode(str, Enum):
    INTRINSIC = "intrinsic"
    """Candidate judged against the specification only."""
    EXTRINSIC = "extrinsic"
    """Candidate judged against a reference diagram."""


class MetricId(str, Enum):
    """The 8 metrics (PLAN §2.5). Values are stable API identifiers."""

    SYNTAX = "syntax"
    CODEBLEU = "codebleu"
    EMBEDDING_SPEC = "embedding_spec"
    LLM_JUDGE_SPEC = "llm_judge_spec"
    EMBEDDING_REFERENCE = "embedding_reference"
    LLM_JUDGE_REFERENCE = "llm_judge_reference"
    GRAPH_SIMILARITY = "graph_similarity"
    HEURISTICS = "heuristics"


class MetricInfo(ContractModel):
    """Static metadata of a metric (served by ``GET /v1/metrics``)."""

    id: MetricId
    number: int = Field(description="Row number in PLAN §2.5.")
    name: str
    family: MetricFamily
    mode: MetricMode
    needs_reference: bool
    needs_judge: bool
    needs_embedding: bool
    calibrated: bool = Field(description="Has a calibrated threshold (binarised as a classifier).")
    in_default_suite: bool = Field(description="Run by `POST /v1/evaluate` when no metrics are selected.")
    description: str


METRICS: dict[MetricId, MetricInfo] = {
    info.id: info
    for info in (
        MetricInfo(
            id=MetricId.SYNTAX, number=1, name="Syntax check",
            family=MetricFamily.SYNTACTIC, mode=MetricMode.INTRINSIC,
            needs_reference=False, needs_judge=False, needs_embedding=False,
            calibrated=False, in_default_suite=True,
            description="Parse rate / syntax check of the restricted PlantUML subset (binary).",
        ),
        MetricInfo(
            id=MetricId.CODEBLEU, number=2, name="CodeBLEU",
            family=MetricFamily.SYNTACTIC, mode=MetricMode.EXTRINSIC,
            needs_reference=True, needs_judge=False, needs_embedding=False,
            calibrated=True, in_default_suite=False,
            description="CodeBLEU against the reference diagram (threshold 0.517, not selected in the paper).",
        ),
        MetricInfo(
            id=MetricId.EMBEDDING_SPEC, number=3, name="Spec-diagram embedding similarity",
            family=MetricFamily.SEMANTIC, mode=MetricMode.INTRINSIC,
            needs_reference=False, needs_judge=False, needs_embedding=True,
            calibrated=True, in_default_suite=True,
            description="Cosine similarity between specification and diagram embeddings.",
        ),
        MetricInfo(
            id=MetricId.LLM_JUDGE_SPEC, number=4, name="LLM judge (specification)",
            family=MetricFamily.SEMANTIC, mode=MetricMode.INTRINSIC,
            needs_reference=False, needs_judge=True, needs_embedding=False,
            calibrated=True, in_default_suite=True,
            description="LLM judge given the specification only.",
        ),
        MetricInfo(
            id=MetricId.EMBEDDING_REFERENCE, number=5, name="Reference-diagram embedding similarity",
            family=MetricFamily.SEMANTIC, mode=MetricMode.EXTRINSIC,
            needs_reference=True, needs_judge=False, needs_embedding=True,
            calibrated=True, in_default_suite=True,
            description="Cosine similarity between reference and candidate diagram embeddings.",
        ),
        MetricInfo(
            id=MetricId.LLM_JUDGE_REFERENCE, number=6, name="LLM judge (specification + reference)",
            family=MetricFamily.SEMANTIC, mode=MetricMode.EXTRINSIC,
            needs_reference=True, needs_judge=True, needs_embedding=False,
            calibrated=True, in_default_suite=True,
            description="LLM judge given the specification and the reference diagram.",
        ),
        MetricInfo(
            id=MetricId.GRAPH_SIMILARITY, number=7, name="Structural graph similarity",
            family=MetricFamily.STRUCTURAL, mode=MetricMode.EXTRINSIC,
            needs_reference=True, needs_judge=False, needs_embedding=True,
            calibrated=True, in_default_suite=True,
            description="Graph similarity with embedding-based node matching (threshold 0.483). "
            "Listed as semantic in the paper table; grouped as structural here.",
        ),
        MetricInfo(
            id=MetricId.HEURISTICS, number=8, name="Heuristics",
            family=MetricFamily.STRUCTURAL, mode=MetricMode.INTRINSIC,
            needs_reference=False, needs_judge=False, needs_embedding=False,
            calibrated=False, in_default_suite=True,
            description="Structural heuristics (default: the 11 reported in the paper).",
        ),
    )
}

DEFAULT_HEURISTICS: tuple[str, ...] = (
    "num_components",
    "num_interfaces",
    "num_connectors",
    "fan_out_mean",
    "density",
    "modularity",
    "cyclic_component_ratio",
    "unresolved_dependency_ratio",
    "unused_interface_ratio",
    "orphan_components",
    "propagation_cost",
)
"""The 11 heuristics reported in the paper (RQ4, ``HEUR`` in ``notebooks/icsa2027_analysis.py``)."""


def default_suite(has_reference: bool) -> list[MetricId]:
    """Metrics run by default, dropping the extrinsic ones when there is no reference."""
    return [
        info.id
        for info in METRICS.values()
        if info.in_default_suite and (has_reference or not info.needs_reference)
    ]


class ReferenceInput(ContractModel):
    """A reference diagram: either a dataset diagram (item + diagram id) or free PlantUML text."""

    item_id: str | None = None
    diagram_id: str | None = Field(default=None, description="Defaults to the item's first base diagram.")
    text: str | None = None

    @model_validator(mode="after")
    def _one_source(self) -> "ReferenceInput":
        if (self.text is None) == (self.item_id is None):
            raise ValueError("Exactly one of `item_id` or `text` must be set.")
        if self.diagram_id is not None and self.item_id is None:
            raise ValueError("`diagram_id` requires `item_id`.")
        return self


class EvaluationRequest(ContractModel):
    candidate: str = Field(min_length=1, description="PlantUML of the diagram to evaluate.")
    specification: str | None = Field(default=None, description="Required by intrinsic semantic metrics.")
    source_item_id: str | None = None
    reference: ReferenceInput | None = None
    metrics: list[MetricId] | None = Field(default=None, description="None = default suite.")
    judge_model: str | None = Field(default=None, description="Catalog model id; None = default judge.")
    embedding_model: str | None = Field(default=None, description="None = default embedding model.")
    heuristics: list[str] | Literal["default", "all"] = "default"


class HeuristicValue(ContractModel):
    name: str
    value: float | None
    direction: Literal["higher_better", "lower_better", "neutral"] | None = None
    expert_median: float | None = None


class MetricStatus(str, Enum):
    OK = "ok"
    SKIPPED = "skipped"
    """Not applicable (e.g. extrinsic metric without a reference)."""
    ERROR = "error"


class MetricResult(ContractModel):
    metric: MetricId
    family: MetricFamily
    mode: MetricMode
    status: MetricStatus = MetricStatus.OK
    raw_value: float | None = None
    threshold: float | None = None
    decision: bool | None = Field(default=None, description="raw_value >= threshold (or the judge label).")
    pi: float | None = Field(default=None, description="π = (PPV − FPR)/(TPR − FPR).")
    calibration_id: str | None = None
    calibration_backend: CalibrationBackend | None = None
    provisional: bool = Field(default=False, description="Threshold not yet recalibrated for this backend.")
    model: str | None = Field(default=None, description="Judge or embedding model used.")
    heuristics: list[HeuristicValue] | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class EvaluationReport(ContractModel):
    id: str | None = None
    created_at: datetime | None = None
    request: EvaluationRequest
    results: list[MetricResult]
    calibration_version: str | None = None
    code_version: str | None = None


class MetricsCatalog(ContractModel):
    """Response of ``GET /v1/metrics``."""

    metrics: list[MetricInfo]
    default_heuristics: list[str]
    calibrations: list[dict[str, Any]] = Field(
        default_factory=list, description="Available calibrations (filled by M3)."
    )


def metrics_catalog() -> MetricsCatalog:
    return MetricsCatalog(metrics=list(METRICS.values()), default_heuristics=list(DEFAULT_HEURISTICS))
