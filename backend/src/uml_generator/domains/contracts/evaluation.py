"""Evaluation contracts: the 8 metrics of PLAN §2.5, requests and per-metric reports."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from uml_generator.domains.contracts.common import CalibrationBackend, CalibrationStatus, ContractModel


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
    calibration_status: CalibrationStatus = Field(
        default=CalibrationStatus.NOT_APPLICABLE,
        description="Calibration of the threshold for the judge/embedding model in use (the default models "
        "in `GET /v1/metrics`). `provisional`: no calibration exists for that model/backend yet.",
    )
    provisional: bool = Field(
        default=False, description="Shortcut for calibration_status == provisional."
    )
    calibration_reason: str | None = Field(
        default=None, description="Why the status is `stale` (dataset version or served model changed)."
    )
    calibrated_models: list[str] = Field(
        default_factory=list,
        description="Judge / embedding models with a calibration valid for the catalog's backend "
        "(filled by `GET /v1/metrics`).",
    )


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


class CalibrationEntry(ContractModel):
    """One calibrated classifier: the binarisation threshold of a metric for a model/backend and its
    out-of-fold rates on the calibration set (PLAN §2.5)."""

    metric: MetricId
    mode: MetricMode
    model: str | None = Field(default=None, description="Judge or embedding model; None = model-independent.")
    model_host: str | None = Field(default=None, description="Host of a judge model (llamacpp, gemini, ...).")
    backend: CalibrationBackend | None = Field(
        default=None, description="Serving backend (embedding metrics: st-hf or llamacpp-gguf)."
    )
    dataset: str = Field(default="all", description="`all` (the calibration) or a per-dataset breakdown.")
    threshold: float | None = Field(default=None, description="None for LLM judges (binary output).")
    tpr: float
    fpr: float
    precision: float | None = Field(default=None, description="Positive predictive value of the classifier.")
    f1: float | None = None
    accuracy: float | None = None
    support_positive: int | None = None
    support_negative: int | None = None
    selected: bool | None = Field(
        default=None, description="ICSA selection rule: out-of-fold F1 >= 0.7 (dataset `all` only)."
    )
    model_identity: dict[str, Any] | None = Field(
        default=None,
        description="Identity of the model as reported by the llama.cpp endpoint when calibrated "
        "(`domains/model_identity.py`: served id, file, quantization, size, ...); None = unknown.",
    )
    dataset_version: str | None = Field(
        default=None,
        description="Dataset version of the calibration inputs (`storage/dataset_version.py`); None = unknown.",
    )
    code_version: str | None = Field(default=None, description="Code version (git commit) that computed it.")


class CalibrationInfo(ContractModel):
    """A set of calibrated thresholds and the models / embedding backend they are valid for."""

    id: str
    description: str
    metrics: list[MetricId]
    models: list[str] = Field(
        default_factory=list, description="Judge or embedding models covered; empty = model-independent."
    )
    backend: CalibrationBackend | None = Field(
        default=None, description="Embedding backend the calibration was computed with (embedding metrics)."
    )
    version: str | None = Field(default=None, description="Calibration data version (date of the run).")
    method: str | None = None
    provenance_note: str | None = Field(
        default=None, description="Notes on the provenance fields (e.g. why the dataset version is unknown)."
    )
    entries: list[CalibrationEntry] = Field(default_factory=list, exclude=True)


CALIBRATION_FILE_GLOB = "calibration_*.json"
"""Shipped calibration sets: ``src/uml_generator/data/calibration_<id>.json`` (package data)."""

CALIBRATION_DIR_ENV = "COMPOGEN_CALIBRATION_DIR"
"""Writable directory of the service's own (automatic) recalibrations. Its ``calibration_<id>.json`` files
replace the shipped files of the same name; unset = shipped sets only."""


def calibration_dir() -> Any:
    """The writable calibration directory (``COMPOGEN_CALIBRATION_DIR``) as a ``Path``, or None when unset."""
    import os
    from pathlib import Path

    value = os.environ.get(CALIBRATION_DIR_ENV, "").strip()
    return Path(value) if value else None


def load_calibration_sets(directory: Any = None) -> tuple[CalibrationInfo, ...]:
    """Loads the calibration sets (ICSA ``st-hf`` ones and the ``llamacpp-gguf`` recalibrations).

    Args:
        directory: Optional directory (a ``Path`` or importlib resource) with ``calibration_*.json``
            files: only that directory is read. By default, the package data of ``uml_generator.data``,
            with the files of ``COMPOGEN_CALIBRATION_DIR`` (when set) replacing shipped files of the same name.

    Returns:
        The calibration sets with their entries, sorted by id.
    """
    import fnmatch
    import json
    from importlib import resources
    from pathlib import Path

    if directory is not None:
        roots: list[Any] = [Path(directory)]
    else:
        override = calibration_dir()
        roots = [override] if override is not None and override.is_dir() else []
        roots.append(resources.files("uml_generator.data"))
    files: dict[str, Any] = {}
    for root in roots:  # the first root wins for a file name (override before package data)
        for path in root.iterdir():  # Traversable: also works for namespace packages spanning several dirs
            if fnmatch.fnmatch(path.name, CALIBRATION_FILE_GLOB):
                files.setdefault(path.name, path)
    sets: list[CalibrationInfo] = []
    for _, path in sorted(files.items()):
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = [CalibrationEntry.model_validate(e) for e in raw.pop("entries", [])]
        raw.pop("$comment", None)
        raw.pop("source", None)
        metrics = list(dict.fromkeys(e.metric for e in entries))
        models = sorted({e.model for e in entries if e.model})
        sets.append(CalibrationInfo(**raw, metrics=metrics, models=models, entries=entries))
    return tuple(sorted(sets, key=lambda c: c.id))


CALIBRATIONS: tuple[CalibrationInfo, ...] = load_calibration_sets()
"""Known calibrations: ICSA 2027 (``icsa2027-*``, sentence-transformers backend ``st-hf`` for the embedding
metrics) and the M3 recalibrations for the remote ``llamacpp-gguf`` backend (``llamacpp-gguf-*``). Metrics
whose model/backend has no entry are provisional."""


def current_calibrations() -> tuple[CalibrationInfo, ...]:
    """The calibration registry in use (``CALIBRATIONS``, replaced by `reload_calibrations`)."""
    return CALIBRATIONS


def reload_calibrations() -> tuple[CalibrationInfo, ...]:
    """Re-reads the calibration sets (e.g. after an automatic recalibration) and makes them current."""
    global CALIBRATIONS
    CALIBRATIONS = load_calibration_sets()
    return CALIBRATIONS


def find_calibration(
    metric: MetricId,
    *,
    model: str | None = None,
    backend: CalibrationBackend | None = None,
    dataset: str = "all",
    calibrations: tuple[CalibrationInfo, ...] | None = None,
) -> tuple[CalibrationInfo, CalibrationEntry] | None:
    """Looks up the calibration of a metric by (metric, mode, model, backend, dataset).

    The mode is implied by the metric. Model-independent metrics (CodeBLEU) ignore ``model``. For the
    embedding-based metrics the backend must match (an ``st-hf`` threshold is not valid for
    ``llamacpp-gguf`` scores); for the judges a calibration without a backend matches any backend.

    Returns:
        The calibration set and entry, or None.
    """
    info = METRICS[metric]
    for calibration in calibrations if calibrations is not None else CALIBRATIONS:
        for entry in calibration.entries:
            if entry.metric != metric or entry.mode != info.mode or entry.dataset != dataset:
                continue
            if (info.needs_judge or info.needs_embedding) and entry.model != model:
                continue
            if info.needs_embedding and entry.backend != backend:
                continue
            if info.needs_judge and entry.backend not in (None, backend):
                continue
            return calibration, entry
    return None


def stale_reason(
    entry: CalibrationEntry,
    *,
    model_identity: dict[str, Any] | None = None,
    dataset_version: str | None = None,
) -> str | None:
    """Why a calibration entry is stale for the current model identity / dataset version, or None.

    Each check only applies when both sides are known: an unknown recorded or current value never makes a
    calibration stale (e.g. ICSA in-process calibrations, or an unreachable endpoint).
    """
    from uml_generator.domains.model_identity import compare_identities

    reasons = []
    if entry.dataset_version and dataset_version and entry.dataset_version != dataset_version:
        reasons.append(f"dataset version changed ({entry.dataset_version} -> {dataset_version})")
    identity = compare_identities(entry.model_identity, model_identity)
    if identity:
        reasons.append(identity)
    return ("; ".join(reasons) + "; recalibration needed") if reasons else None


def calibration_lookup(
    metric: MetricId,
    *,
    model: str | None = None,
    backend: CalibrationBackend | None = CalibrationBackend.LLAMACPP_GGUF,
    model_identity: dict[str, Any] | None = None,
    dataset_version: str | None = None,
    calibrations: tuple[CalibrationInfo, ...] | None = None,
) -> tuple[CalibrationStatus, tuple[CalibrationInfo, CalibrationEntry] | None, str | None]:
    """(status, calibration found, stale reason) of a metric for a model, served identity and dataset."""
    if not METRICS[metric].calibrated:
        return CalibrationStatus.NOT_APPLICABLE, None, None
    found = find_calibration(metric, model=model, backend=backend, calibrations=calibrations)
    if found is None:
        return CalibrationStatus.PROVISIONAL, None, None
    reason = stale_reason(found[1], model_identity=model_identity, dataset_version=dataset_version)
    return (CalibrationStatus.STALE if reason else CalibrationStatus.CALIBRATED), found, reason


def calibration_status(
    metric: MetricId,
    *,
    judge_model: str | None = None,
    embedding_model: str | None = None,
    embedding_backend: CalibrationBackend = CalibrationBackend.LLAMACPP_GGUF,
    model_identity: dict[str, Any] | None = None,
    dataset_version: str | None = None,
) -> CalibrationStatus:
    """Calibration status of a metric for the given judge / embedding model.

    Args:
        metric: The metric.
        judge_model: The LLM judge model (for the judge metrics).
        embedding_model: The embedding model (for the embedding and graph-similarity metrics).
        embedding_backend: The serving backend; services always use the remote ``llamacpp-gguf``.
        model_identity: Identity of the model as served now (None = unknown, not compared).
        dataset_version: Current dataset version (None = unknown, not compared).

    Returns:
        ``calibrated``, ``stale`` (calibrated on another dataset version / served model), ``provisional``
        (needs a calibration that does not exist for this model), or ``not_applicable`` (the metric has no
        calibrated threshold).
    """
    model = judge_model if METRICS[metric].needs_judge else embedding_model
    status, _, _ = calibration_lookup(
        metric, model=model, backend=embedding_backend, model_identity=model_identity,
        dataset_version=dataset_version,
    )
    return status


def calibrated_models(metric: MetricId, backend: CalibrationBackend | None = None) -> list[str]:
    """Models with a calibration of the metric; with ``backend``, only those valid for that backend."""
    needs_embedding = METRICS[metric].needs_embedding
    models: list[str] = []
    for calibration in CALIBRATIONS:
        for entry in calibration.entries:
            if entry.metric != metric or entry.dataset != "all" or not entry.model:
                continue
            if backend is not None and entry.backend != backend and (needs_embedding or entry.backend is not None):
                continue
            if entry.model not in models:
                models.append(entry.model)
    return models


def rogan_gladen(rate: float, tpr: float, fpr: float) -> float | None:
    """π = (rate − FPR)/(TPR − FPR) clipped to [0, 1] (PLAN §2.5; ``rogan_gladen`` in the ICSA analysis).

    ``rate`` is the observed acceptance rate (share of decisions that are positive; the "PPV" of PLAN §2.5).
    For one diagram the rate is 0 or 1, so π is 0 or 1; over a set of diagrams it estimates the share of
    correct ones, corrected for the classifier's errors. None when TPR == FPR (uninformative classifier).
    """
    if tpr == fpr:
        return None
    return min(1.0, max(0.0, (rate - fpr) / (tpr - fpr)))


def default_suite(has_reference: bool) -> list[MetricId]:
    """Metrics run by default, dropping the extrinsic ones when there is no reference."""
    return [
        info.id
        for info in METRICS.values()
        if info.in_default_suite and (has_reference or not info.needs_reference)
    ]


MAX_DIAGRAM_CHARS = 50_000
"""Size limit of candidate / reference diagrams (the expert diagrams are at most ~2.3k characters; graph
matching cost grows quadratically with the number of nodes)."""
MAX_SPECIFICATION_CHARS = 100_000
"""Size limit of a specification (the dataset's longest is ~5.2k characters)."""


class ReferenceInput(ContractModel):
    """A reference diagram: either a dataset diagram (item + diagram id) or free PlantUML text."""

    item_id: str | None = Field(default=None, max_length=256)
    diagram_id: str | None = Field(
        default=None,
        max_length=128,
        description="A base diagram of the item (e.g. `v0_base`). When omitted, the candidate is compared "
        "with every base diagram of the item and the best score is reported (ICSA rule: a diagram matching "
        "either expert diagram is accepted).",
    )
    text: str | None = Field(default=None, min_length=1, max_length=MAX_DIAGRAM_CHARS)

    @model_validator(mode="after")
    def _one_source(self) -> "ReferenceInput":
        if (self.text is None) == (self.item_id is None):
            raise ValueError("Exactly one of `item_id` or `text` must be set.")
        if self.diagram_id is not None and self.item_id is None:
            raise ValueError("`diagram_id` requires `item_id`.")
        return self


class EvaluationRequest(ContractModel):
    candidate: str = Field(min_length=1, max_length=MAX_DIAGRAM_CHARS, description="PlantUML of the diagram to evaluate.")
    specification: str | None = Field(
        default=None, max_length=MAX_SPECIFICATION_CHARS, description="Required by intrinsic semantic metrics."
    )
    source_item_id: str | None = Field(default=None, max_length=256)
    reference: ReferenceInput | None = None
    metrics: list[MetricId] | None = Field(default=None, description="None = default suite.")
    judge_model: str | None = Field(default=None, max_length=256, description="Catalog model id; None = default judge.")
    embedding_model: str | None = Field(default=None, max_length=256, description="None = default embedding model.")
    heuristics: Annotated[list[str], Field(max_length=200)] | Literal["default", "all"] = "default"
    options: "EvaluationOptions | None" = Field(default=None, description="Latency/accuracy trade-offs.")


class EvaluationOptions(ContractModel):
    """Run options of an evaluation (all optional; defaults keep the ICSA computation)."""

    graph_similarity_steps: int | None = Field(
        default=None, ge=100, le=5000,
        description="Optimisation steps of the graph matching. None = 5000 (ICSA, the calibrated setting, "
        "about 20 s of CPU per direction and reference). Fewer steps are faster but shift the score; the "
        "result is then flagged provisional (see docs/m3_evaluation.md).",
    )
    metric_timeout_seconds: float | None = Field(
        default=None, gt=0, le=600,
        description="Per-metric time limit of a synchronous request (service default otherwise). A metric "
        "that runs over is reported with status `error` and `details.timeout = true`.",
    )


class HeuristicValue(ContractModel):
    name: str
    value: float | None
    direction: Literal["higher_better", "lower_better", "neutral"] | None = None
    expert_median: float | None = Field(
        default=None, description="Median over the expert (`base`) diagrams of all datasets."
    )
    label: str | None = None
    category: str | None = None
    strict: bool | None = Field(
        default=None, description="False when the direction is only usually preferable (starred in the table)."
    )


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
    calibration_status: CalibrationStatus | None = None
    calibration_reason: str | None = Field(
        default=None, description="Why the status is `stale`: no decision/π from the stale threshold."
    )
    model: str | None = Field(default=None, description="Judge or embedding model used.")
    heuristics: list[HeuristicValue] | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class EvaluationJobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


class EvaluationJob(ContractModel):
    """An asynchronous evaluation (``POST /v1/evaluate/jobs``), polled with ``GET /v1/evaluate/jobs/{id}``."""

    id: str
    status: EvaluationJobStatus
    created_at: datetime
    finished_at: datetime | None = None
    report: "EvaluationReport | None" = None
    error: str | None = None


class PiRequest(ContractModel):
    """Aggregate π over a set of decisions of one calibrated metric (``POST /v1/calibrations/pi``)."""

    metric: MetricId
    model: str | None = None
    backend: CalibrationBackend | None = CalibrationBackend.LLAMACPP_GGUF
    dataset: str = "all"
    decisions: list[bool] | None = Field(default=None, max_length=1_000_000, description="Per-diagram decisions.")
    acceptance_rate: float | None = Field(default=None, ge=0, le=1, description="Or the acceptance rate.")

    @model_validator(mode="after")
    def _one_input(self) -> "PiRequest":
        if (self.decisions is None) == (self.acceptance_rate is None):
            raise ValueError("Exactly one of `decisions` or `acceptance_rate` must be set.")
        if self.decisions is not None and not self.decisions:
            raise ValueError("`decisions` must not be empty.")
        return self


class PiResult(ContractModel):
    metric: MetricId
    acceptance_rate: float
    pi: float | None
    n: int | None = None
    calibration_id: str
    calibration: CalibrationEntry


class EvaluationReport(ContractModel):
    id: str | None = None
    created_at: datetime | None = None
    request: EvaluationRequest
    results: list[MetricResult]
    calibration_version: str | None = None
    code_version: str | None = None


# --- SSE stream of POST /v1/evaluate (Accept: text/event-stream) -----------------------------------
# Wire format as in generation: `id: <n>` / `event: <type>` / `data: {"type": ..., "data": ...}`.
# `started` lists the metrics that will run; one `metric` event per metric as soon as it finishes
# (completion order); the stream ends with exactly one `report` (results in request order, the same
# report the JSON response returns) or `error`.


class EvaluationStartedData(ContractModel):
    metrics: list[MetricId]


class EvaluationStartedEvent(ContractModel):
    type: Literal["started"] = "started"
    data: EvaluationStartedData


class MetricEvent(ContractModel):
    type: Literal["metric"] = "metric"
    data: MetricResult


class EvaluationReportEvent(ContractModel):
    type: Literal["report"] = "report"
    data: EvaluationReport


class EvaluationErrorData(ContractModel):
    message: str
    error_type: str | None = None
    status_code: int | None = None


class EvaluationErrorEvent(ContractModel):
    type: Literal["error"] = "error"
    data: EvaluationErrorData


EvaluationEvent = Annotated[
    EvaluationStartedEvent | MetricEvent | EvaluationReportEvent | EvaluationErrorEvent,
    Field(discriminator="type"),
]
"""One SSE event of ``POST /v1/evaluate`` with ``Accept: text/event-stream``."""


class MetricsCatalog(ContractModel):
    """Response of ``GET /v1/metrics``."""

    metrics: list[MetricInfo]
    default_heuristics: list[str]
    calibrations: list[CalibrationInfo] = Field(
        default_factory=list, description="Available calibrations (ICSA st-hf and M3 llamacpp-gguf sets)."
    )
    judge_model: str | None = Field(default=None, description="Default LLM judge the statuses refer to.")
    embedding_model: str | None = Field(default=None, description="Default embedding model the statuses refer to.")
    embedding_backend: CalibrationBackend = CalibrationBackend.LLAMACPP_GGUF


def metrics_catalog(
    judge_model: str | None = None,
    embedding_model: str | None = None,
    embedding_backend: CalibrationBackend = CalibrationBackend.LLAMACPP_GGUF,
    *,
    model_identity: Any = None,
    dataset_version: str | None = None,
) -> MetricsCatalog:
    """The metric registry with calibration statuses for the given (default) judge / embedding model.

    ``model_identity`` maps a model id to its served identity (callable, None = unknown);
    ``dataset_version`` is the current dataset version (None = unknown).
    """
    metrics = []
    for info in METRICS.values():
        model = judge_model if info.needs_judge else embedding_model
        identity = model_identity(model) if (model_identity is not None and model) else None
        status, _, reason = calibration_lookup(
            info.id, model=model, backend=embedding_backend, model_identity=identity,
            dataset_version=dataset_version,
        )
        metrics.append(info.model_copy(update={
            "calibration_status": status, "provisional": status == CalibrationStatus.PROVISIONAL,
            "calibration_reason": reason,
            "calibrated_models": calibrated_models(info.id, embedding_backend) if info.calibrated else [],
        }))
    return MetricsCatalog(
        metrics=metrics,
        default_heuristics=list(DEFAULT_HEURISTICS),
        calibrations=list(CALIBRATIONS),
        judge_model=judge_model,
        embedding_model=embedding_model,
        embedding_backend=embedding_backend,
    )


EvaluationRequest.model_rebuild()
EvaluationJob.model_rebuild()
EvaluationReportEvent.model_rebuild()
