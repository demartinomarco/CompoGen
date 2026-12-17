"""Evaluation engine of the evaluation service: request → per-metric results with calibrated decisions.

Responsibilities on top of the pure metric functions (`evaluation_api.metrics`):

- input resolution: specification from ``source_item_id``, references from dataset items (all base diagrams
  unless a ``diagram_id`` is given; best score wins, the ICSA rule) or free text, default judge / embedding
  models from the catalog;
- calibration: threshold, decision and π from the registry (``domains.contracts.evaluation``), lookup by
  (metric, mode, model, backend ``llamacpp-gguf``, dataset ``all``); metrics without a calibration for the
  model in use are ``provisional`` (raw score only, no threshold/π);
- latency: metrics run concurrently with a per-metric timeout; graph similarity runs its matching directions
  in worker processes; parsed graphs, graph-similarity scores and judge answers are cached (embeddings are
  cached by the embedding client); asynchronous jobs for long runs (`JobStore`).
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import subprocess
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, as_completed, wait
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib import resources
from typing import Any, Callable, Iterator

from uml_generator.domains.contracts.common import CalibrationBackend, CalibrationStatus
from uml_generator.domains.contracts.evaluation import (
    DEFAULT_HEURISTICS,
    METRICS,
    EvaluationEvent,
    EvaluationJob,
    EvaluationJobStatus,
    EvaluationReport,
    EvaluationReportEvent,
    EvaluationRequest,
    EvaluationStartedData,
    EvaluationStartedEvent,
    HeuristicValue,
    MetricEvent,
    MetricId,
    MetricResult,
    MetricStatus,
    calibration_lookup,
    default_suite,
    rogan_gladen,
)
from uml_generator.env import redact
from uml_generator.evaluation_api.metrics import METRIC_FUNCTIONS, MetricConfig, MetricOutcome
from uml_generator.evalutation.plantuml_parser.errors import ParserError

logger = logging.getLogger(__name__)

METRIC_TIMEOUT_ENV = "COMPOGEN_EVAL_METRIC_TIMEOUT_SECONDS"
DEFAULT_METRIC_TIMEOUT_SECONDS = 120.0
SERVICE_BACKEND = CalibrationBackend.LLAMACPP_GGUF
ICSA_GRAPH_STEPS = 5000


class EvaluationInputError(ValueError):
    """Invalid evaluation input (unknown item/diagram, non-base reference, ...): HTTP 422."""


@dataclass(frozen=True)
class Reference:
    id: str
    text: str


@dataclass
class ResolvedRequest:
    candidate: str
    specification: str | None
    references: list[Reference]
    metrics: list[MetricId]
    judge_model: str | None
    judge_host: str | None
    embedding_model: str | None
    heuristics: list[str]
    graph_steps: int | None
    timeout: float
    dataset: str = "all"
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------------------
# Static data: heuristic metadata and expert medians
# --------------------------------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def expert_medians() -> dict[str, dict[str, float | None]]:
    """Medians of the heuristics over the expert ``base`` diagrams (``all`` and per dataset)."""
    raw = json.loads(resources.files("uml_generator.data").joinpath("heuristics_expert_medians.json").read_text())
    return raw["medians"]


@functools.lru_cache(maxsize=1)
def heuristic_catalog() -> dict[str, Any]:
    from uml_generator.evalutation.heuristics import HEURISTIC_METRICS

    return {m.key: m for m in HEURISTIC_METRICS}


_DIRECTION = {"higher": "higher_better", "lower": "lower_better", "context-dependent": "neutral"}


def heuristic_selection(selection: list[str] | str) -> list[str]:
    keys = list(heuristic_catalog())
    if selection == "default":
        return list(DEFAULT_HEURISTICS)
    if selection == "all":
        return keys
    unknown = [k for k in selection if k not in heuristic_catalog()]
    if unknown:
        raise EvaluationInputError(f"Unknown heuristics: {', '.join(unknown)}")
    return list(selection)


# --------------------------------------------------------------------------------------------------
# Caches
# --------------------------------------------------------------------------------------------------


class LRUCache:
    """Small thread-safe LRU map."""

    def __init__(self, max_items: int = 2048) -> None:
        self._data: OrderedDict[Any, Any] = OrderedDict()
        self._max = max_items
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                return self._data[key]
            return None

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)


def _digest(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, default=str).encode("utf-8")).hexdigest()


@functools.lru_cache(maxsize=1024)
def cached_parse_graph(text: str):
    """Parsed graph of a diagram text (cached; graphs are only read by the metrics)."""
    from uml_generator.evalutation.single_diagram import parse_graph

    return parse_graph(text)


class _CachingJudge:
    """Wraps a judge and caches its answers (greedy decoding: same input, same answer)."""

    def __init__(self, judge: Any, cache: LRUCache) -> None:
        self._judge = judge
        self._cache = cache
        self.model = judge.model

    def judge(self, specification, candidate, eval_type, reference=None):
        key = ("judge", self.model, _digest(specification, candidate, eval_type, reference))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        result = self._judge.judge(specification, candidate, eval_type, reference)
        if result.decision is not None:
            self._cache.put(key, result)
        return result


def _code_version() -> str | None:
    if os.environ.get("COMPOGEN_CODE_VERSION"):
        return os.environ["COMPOGEN_CODE_VERSION"]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=2,
            cwd=os.path.dirname(__file__),
        )
        return out.stdout.strip() or None
    except Exception:
        return None


# --------------------------------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------------------------------


def _default_embedder_factory(model: str):
    from uml_generator.evalutation.embedding_cache import get_remote_embedding

    return get_remote_embedding(model)


def _default_judge_factory(model: str, host: str | None):
    from uml_generator.domains.capabilities import get_catalog
    from uml_generator.evaluation_api.judges import make_judge

    host = host or "llamacpp"
    entry = get_catalog().find(host, model)
    return make_judge(
        model, host,
        prompt_formats=entry.prompt_formats if entry else None,
        supports_gcd=bool(entry.supports_gcd) if entry and entry.supports_gcd is not None else True,
    )


def _default_graph_similarity_factory(steps: int | None):
    from uml_generator.evaluation_api.graph_pool import ParallelGraphSimilarity

    return ParallelGraphSimilarity(steps=steps)


def _default_models() -> tuple[tuple[str | None, str | None], str | None]:
    """((judge model, judge host), embedding model) from the catalog defaults."""
    from uml_generator.domains.capabilities import ModelRole, configured_default, get_catalog

    try:
        catalog = get_catalog()
        judge = catalog.default(ModelRole.JUDGE)
        embedding = catalog.default(ModelRole.EMBEDDING)
        judge_model = judge.model if judge and judge.model else configured_default(ModelRole.JUDGE)
        judge_host = judge.model_host.value if judge and judge.model_host else "llamacpp"
        embedding_model = embedding.model if embedding and embedding.model else configured_default(ModelRole.EMBEDDING)
        return (judge_model, judge_host), embedding_model
    except Exception as exc:  # the catalog is optional for the engine
        logger.warning("No model catalog: %s", exc)
        return (None, None), None


def _host_of(model: str) -> str:
    from uml_generator.domains.capabilities import get_catalog

    try:
        for entry in get_catalog().models:
            if entry.model == model and not entry.embedding:
                return entry.model_host.value
    except Exception:
        pass
    return "llamacpp"


def find_item(store: dict, item_id: str):
    """A dataset item by API id (``<dataset>_<item>``, `DatasetItem.make_item_id`) or store key (``<dataset>/<item>``)."""
    item = store.get(item_id)
    if item is not None:
        return item
    return next((i for i in store.values() if i.make_item_id() == item_id), None)


class EvaluationEngine:
    """Runs evaluation requests (synchronously, with per-metric timeouts) and builds the reports."""

    def __init__(
        self,
        *,
        embedder_factory: Callable[[str], Any] | None = None,
        judge_factory: Callable[[str, str | None], Any] | None = None,
        graph_similarity_factory: Callable[[int | None], Any] | None = None,
        default_models: Callable[[], tuple[tuple[str | None, str | None], str | None]] | None = None,
        dataset_store: Callable[[], dict] | None = None,
        metric_timeout: float | None = None,
        max_workers: int = 16,
        identity_provider: Callable[[str], dict | None] | None = None,
        dataset_version: Callable[[], str | None] | None = None,
    ) -> None:
        self._embedder_factory = embedder_factory or _default_embedder_factory
        self._judge_factory = judge_factory or _default_judge_factory
        self._graph_similarity_factory = graph_similarity_factory or _default_graph_similarity_factory
        self._default_models = default_models or _default_models
        if dataset_store is None:
            from uml_generator.storage.dataset_store import get_dataset_store

            dataset_store = get_dataset_store
        self._dataset_store = dataset_store
        if identity_provider is None:
            from uml_generator.domains.model_identity import served_model_identity as identity_provider
        self._identity_provider = identity_provider
        if dataset_version is None:
            from uml_generator.storage.dataset_version import current_dataset_version as dataset_version
        self._dataset_version = dataset_version
        self.metric_timeout = metric_timeout or float(
            os.environ.get(METRIC_TIMEOUT_ENV) or DEFAULT_METRIC_TIMEOUT_SECONDS
        )
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="evaluation")
        self._cache = LRUCache(4096)
        self._judges: dict[tuple[str, str | None], Any] = {}
        self._judges_lock = threading.Lock()
        self._code_version = _code_version()

    # ------------------------------------------------------------------ resolution

    def _item(self, item_id: str):
        item = find_item(self._dataset_store(), item_id)
        if item is None:
            raise EvaluationInputError(f"Unknown dataset item: {item_id!r}")
        return item

    def resolve(self, request: EvaluationRequest, metrics: list[MetricId] | None = None) -> ResolvedRequest:
        specification = request.specification
        dataset = "all"
        if request.source_item_id:
            item = self._item(request.source_item_id)
            if specification is None:
                specification = item.specification_text

        references: list[Reference] = []
        if request.reference is not None:
            ref = request.reference
            if ref.text is not None:
                references.append(Reference(id="text", text=ref.text))
            else:
                item = self._item(ref.item_id)
                bases = sorted((d for d in item.diagrams if d.tag == "base"), key=lambda d: d.version)
                if ref.diagram_id is not None:
                    chosen = [d for d in item.diagrams if d.make_diagram_id() == ref.diagram_id]
                    if not chosen:
                        raise EvaluationInputError(f"Unknown diagram {ref.diagram_id!r} of item {ref.item_id!r}")
                    if chosen[0].tag != "base":
                        raise EvaluationInputError("Only base diagrams can be references.")
                    bases = chosen
                if not bases:
                    raise EvaluationInputError(f"Item {ref.item_id!r} has no base diagram.")
                references = [Reference(id=f"{item.make_item_id()}/{d.make_diagram_id()}", text=d.content) for d in bases]

        (default_judge, default_judge_host), default_embedding = self._default_models()
        judge_model = request.judge_model or default_judge
        judge_host = default_judge_host if judge_model == default_judge else _host_of(judge_model) if judge_model else None
        options = request.options
        selected = metrics or request.metrics or default_suite(bool(references))
        return ResolvedRequest(
            candidate=request.candidate,
            specification=specification,
            references=references,
            metrics=list(dict.fromkeys(selected)),
            judge_model=judge_model,
            judge_host=judge_host,
            embedding_model=request.embedding_model or default_embedding,
            heuristics=heuristic_selection(request.heuristics),
            graph_steps=options.graph_similarity_steps if options else None,
            timeout=(options.metric_timeout_seconds if options and options.metric_timeout_seconds else self.metric_timeout),
            dataset=dataset,
        )

    # ------------------------------------------------------------------ dependencies

    def _judge(self, model: str, host: str | None):
        key = (model, host)
        with self._judges_lock:
            if key not in self._judges:
                self._judges[key] = _CachingJudge(self._judge_factory(model, host), self._cache)
            return self._judges[key]

    def _config(self, metric: MetricId, resolved: ResolvedRequest) -> MetricConfig:
        info = METRICS[metric]
        cfg = MetricConfig(heuristics=resolved.heuristics, parse_graph=cached_parse_graph)
        if info.needs_embedding:
            if not resolved.embedding_model:
                raise ValueError("No embedding model is available.")
            cfg.embedder = self._embedder_factory(resolved.embedding_model)
        if info.needs_judge:
            if not resolved.judge_model:
                raise ValueError("No judge model is available.")
            cfg.judge = self._judge(resolved.judge_model, resolved.judge_host)
        if metric == MetricId.GRAPH_SIMILARITY:
            cfg.graph_similarity = self._graph_similarity_factory(resolved.graph_steps)
        return cfg

    # ------------------------------------------------------------------ one metric

    def _skip_reason(self, metric: MetricId, resolved: ResolvedRequest) -> str | None:
        info = METRICS[metric]
        if info.needs_reference and not resolved.references:
            return "Extrinsic metric: no reference diagram given."
        if metric in (MetricId.EMBEDDING_SPEC, MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE) and not resolved.specification:
            return "No specification given (set `specification` or `source_item_id`)."
        return None

    def _outcomes(self, metric: MetricId, resolved: ResolvedRequest, cfg: MetricConfig) -> list[tuple[Reference | None, MetricOutcome]]:
        function = METRIC_FUNCTIONS[metric]
        if not METRICS[metric].needs_reference:
            return [(None, function(resolved.specification, resolved.candidate, None, cfg))]
        def one(reference: Reference) -> tuple[Reference, MetricOutcome]:
            if metric != MetricId.GRAPH_SIMILARITY:
                return reference, function(resolved.specification, resolved.candidate, reference.text, cfg)
            key = ("graph", getattr(cfg.embedder, "cache_key", resolved.embedding_model), resolved.graph_steps,
                   _digest(resolved.candidate, reference.text))
            outcome = self._cache.get(key)
            if outcome is None:
                outcome = function(resolved.specification, resolved.candidate, reference.text, cfg)
                self._cache.put(key, outcome)
            return reference, outcome

        if len(resolved.references) == 1:
            return [one(resolved.references[0])]
        # several references (e.g. both expert diagrams): score them concurrently (graph matchings run in
        # worker processes, judge/embedding calls are remote)
        with ThreadPoolExecutor(max_workers=len(resolved.references)) as pool:
            outcomes = list(pool.map(one, resolved.references))
        return outcomes

    def run_metric(self, metric: MetricId, resolved: ResolvedRequest) -> MetricResult:
        info = METRICS[metric]
        base = dict(metric=metric, family=info.family, mode=info.mode)
        skip = self._skip_reason(metric, resolved)
        if skip:
            return MetricResult(**base, status=MetricStatus.SKIPPED, error=skip)

        started = time.perf_counter()
        model = resolved.judge_model if info.needs_judge else resolved.embedding_model if info.needs_embedding else None
        try:
            cfg = self._config(metric, resolved)
            outcomes = self._outcomes(metric, resolved, cfg)
        except ParserError as exc:
            return MetricResult(**base, status=MetricStatus.ERROR, model=model,
                                error=f"The candidate does not parse: {exc.message}")
        except Exception as exc:
            message = f"{type(exc).__name__}: {redact(str(exc))}"
            logger.error("Metric %s failed: %s", metric.value, message)  # no traceback: client errors quote URLs
            return MetricResult(**base, status=MetricStatus.ERROR, model=model, error=message)

        result = self._build_result(metric, resolved, outcomes, model)
        result.details["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return result

    def _build_result(
        self,
        metric: MetricId,
        resolved: ResolvedRequest,
        outcomes: list[tuple[Reference | None, MetricOutcome]],
        model: str | None,
    ) -> MetricResult:
        info = METRICS[metric]
        details: dict[str, Any] = {}

        if metric == MetricId.HEURISTICS:
            values = outcomes[0][1].values or {}
            medians = expert_medians()
            catalog = heuristic_catalog()
            heuristics = [
                HeuristicValue(
                    name=key,
                    value=None if values[key] != values[key] else values[key],
                    direction=_DIRECTION[catalog[key].direction.value],
                    expert_median=medians["all"].get(key),
                    label=catalog[key].name,
                    category=catalog[key].category,
                    strict=catalog[key].strict,
                )
                for key in resolved.heuristics
            ]
            details["expert_medians_by_dataset"] = {
                ds: {k: m.get(k) for k in resolved.heuristics} for ds, m in medians.items() if ds != "all"
            }
            return MetricResult(metric=metric, family=info.family, mode=info.mode, heuristics=heuristics,
                                calibration_status=CalibrationStatus.NOT_APPLICABLE, details=details)

        # aggregate over references: best score / any acceptance (ICSA rule)
        reference, outcome = max(
            outcomes, key=lambda ro: (-1.0 if ro[1].raw_value is None else ro[1].raw_value)
        )
        details.update(outcome.details)
        if len(outcomes) > 1 or reference is not None:
            details["reference_id"] = reference.id if reference else None
        if len(outcomes) > 1:
            details["per_reference"] = [
                {"reference_id": r.id if r else None, "raw_value": o.raw_value,
                 **({"decision": o.decision} if o.decision is not None else {})}
                for r, o in outcomes
            ]

        raw = outcome.raw_value
        decision = outcome.decision
        threshold = pi = None
        calibration_id = None
        backend = None
        status = CalibrationStatus.NOT_APPLICABLE
        provisional = False

        reason = None
        if info.calibrated:
            status, found, reason = calibration_lookup(
                metric, model=model, backend=SERVICE_BACKEND,
                model_identity=self._served_identity(model, resolved.judge_host if info.needs_judge else "llamacpp"),
                dataset_version=self._safe_dataset_version(),
            )
            if found is not None and reason is not None:
                calibration, entry = found
                calibration_id = calibration.id
                backend = entry.backend
                if entry.threshold is not None:
                    decision = None  # no decision from a stale threshold (judges keep their own answer)
                details.update(stale_threshold=entry.threshold, calibration_version=calibration.version,
                               calibration_note=f"Stale calibration: {reason}. Raw score only.")
            elif found is not None:
                calibration, entry = found
                calibration_id = calibration.id
                backend = entry.backend
                threshold = entry.threshold
                if threshold is not None:
                    decision = None if raw is None else raw >= threshold
                if decision is not None:
                    pi = rogan_gladen(1.0 if decision else 0.0, entry.tpr, entry.fpr)
                details.update(tpr=entry.tpr, fpr=entry.fpr, precision=entry.precision, f1=entry.f1,
                               calibration_version=calibration.version)
            else:
                provisional = True
                details["calibration_note"] = (
                    f"No calibration of {metric.value} for model {model!r} on backend {SERVICE_BACKEND.value}: "
                    "raw score only."
                )
            if metric == MetricId.GRAPH_SIMILARITY:
                details["steps"] = resolved.graph_steps or ICSA_GRAPH_STEPS
                if resolved.graph_steps and resolved.graph_steps != ICSA_GRAPH_STEPS:
                    provisional = True
                    status = CalibrationStatus.PROVISIONAL
                    details["calibration_note"] = (
                        "Reduced matching steps: the threshold was calibrated at 5000 steps; the decision is "
                        "provisional."
                    )
            if pi is not None:
                details["pi_semantics"] = "per-diagram Rogan-Gladen on a single decision (0 or 1)"

        return MetricResult(
            metric=metric, family=info.family, mode=info.mode, raw_value=raw, threshold=threshold,
            decision=decision, pi=pi, calibration_id=calibration_id, calibration_backend=backend,
            provisional=provisional, calibration_status=status, calibration_reason=reason if status == CalibrationStatus.STALE else None, model=model,
            details=details,
        )

    def _served_identity(self, model: str | None, host: str | None) -> dict | None:
        """Identity of a llama.cpp model as served now (None for API judges or when unknown)."""
        if not model or (host or "llamacpp") != "llamacpp":
            return None
        try:
            return self._identity_provider(model)
        except Exception:  # noqa: BLE001 - unknown identity
            return None

    def _safe_dataset_version(self) -> str | None:
        try:
            return self._dataset_version()
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ requests

    def _run(self, resolved: ResolvedRequest, timeout: float | None) -> list[MetricResult]:
        futures: dict[MetricId, Future] = {
            metric: self._executor.submit(self.run_metric, metric, resolved) for metric in resolved.metrics
        }
        wait(list(futures.values()), timeout=timeout)
        results = []
        for metric, future in futures.items():
            results.append(future.result() if future.done() else self._timeout_result(metric, timeout))
        return results

    @staticmethod
    def _timeout_result(metric: MetricId, timeout: float | None) -> MetricResult:
        info = METRICS[metric]
        return MetricResult(
            metric=metric, family=info.family, mode=info.mode, status=MetricStatus.ERROR,
            error=f"Timed out after {timeout or 0:.0f} s; the computation continues in the background and its "
            "result is cached (retry, or use POST /v1/evaluate/jobs).",
            details={"timeout": True},
        )

    def stream(
        self, request: EvaluationRequest, resolved: ResolvedRequest | None = None, *, timeout: float | None | bool = True,
    ) -> Iterator[EvaluationEvent]:
        """``evaluate`` as events: ``started``, one ``metric`` per metric as it finishes, then the ``report``.

        ``resolved`` lets the caller resolve first, so that input errors are raised before streaming
        starts (422). If the consumer stops early, the running metrics finish in the background (cached).
        """
        resolved = resolved if resolved is not None else self.resolve(request)
        limit = resolved.timeout if timeout is True else (timeout or None)
        futures: dict[Future, MetricId] = {
            self._executor.submit(self.run_metric, metric, resolved): metric for metric in resolved.metrics
        }
        yield EvaluationStartedEvent(data=EvaluationStartedData(metrics=list(resolved.metrics)))
        results: dict[MetricId, MetricResult] = {}
        try:
            for future in as_completed(futures, timeout=limit):
                metric = futures[future]
                results[metric] = future.result()
                yield MetricEvent(data=results[metric])
        except FuturesTimeout:
            for metric in resolved.metrics:
                if metric not in results:
                    results[metric] = self._timeout_result(metric, limit)
                    yield MetricEvent(data=results[metric])
        yield EvaluationReportEvent(data=self._report(request, [results[m] for m in resolved.metrics]))

    def _report(self, request: EvaluationRequest, results: list[MetricResult]) -> EvaluationReport:
        versions = sorted({
            f"{r.calibration_id}@{r.details.get('calibration_version')}" for r in results if r.calibration_id
        })
        return EvaluationReport(
            id=uuid.uuid4().hex,
            created_at=datetime.now(timezone.utc),
            request=request,
            results=results,
            calibration_version=",".join(versions) or None,
            code_version=self._code_version,
        )

    def evaluate(self, request: EvaluationRequest, *, timeout: float | None | bool = True) -> EvaluationReport:
        """Runs the request's metrics (default suite when none). ``timeout=False`` waits for every metric."""
        resolved = self.resolve(request)
        return self._report(request, self._run(resolved, resolved.timeout if timeout is True else (timeout or None)))

    def evaluate_metric(self, metric: MetricId, request: EvaluationRequest) -> MetricResult:
        resolved = self.resolve(request, metrics=[metric])
        return self._run(resolved, resolved.timeout)[0]

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


# --------------------------------------------------------------------------------------------------
# Asynchronous jobs
# --------------------------------------------------------------------------------------------------


class JobStore:
    """In-memory asynchronous evaluations (no per-metric timeout). Finished jobs expire after ``ttl`` seconds."""

    def __init__(self, engine: EvaluationEngine, *, max_workers: int = 2, ttl: float = 3600.0, max_jobs: int = 1000):
        self._engine = engine
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="evaluation-job")
        self._jobs: OrderedDict[str, EvaluationJob] = OrderedDict()
        self._lock = threading.Lock()
        self._ttl = ttl
        self._max_jobs = max_jobs

    def submit(self, request: EvaluationRequest) -> EvaluationJob:
        self._engine.resolve(request)  # validate synchronously (422 on bad input)
        job = EvaluationJob(id=uuid.uuid4().hex, status=EvaluationJobStatus.QUEUED, created_at=datetime.now(timezone.utc))
        with self._lock:
            self._expire()
            self._jobs[job.id] = job
        self._executor.submit(self._run, job.id, request)
        return job

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def get(self, job_id: str) -> EvaluationJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def _update(self, job_id: str, **changes: Any) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id] = self._jobs[job_id].model_copy(update=changes)

    def _run(self, job_id: str, request: EvaluationRequest) -> None:
        self._update(job_id, status=EvaluationJobStatus.RUNNING)
        try:
            report = self._engine.evaluate(request, timeout=False)
            self._update(job_id, status=EvaluationJobStatus.DONE, report=report, finished_at=datetime.now(timezone.utc))
        except Exception as exc:
            self._update(job_id, status=EvaluationJobStatus.ERROR, error=f"{type(exc).__name__}: {redact(str(exc))}",
                         finished_at=datetime.now(timezone.utc))

    def _expire(self) -> None:
        now = datetime.now(timezone.utc)
        for job_id in list(self._jobs):
            job = self._jobs[job_id]
            if job.finished_at and (now - job.finished_at).total_seconds() > self._ttl:
                del self._jobs[job_id]
        if len(self._jobs) >= self._max_jobs:  # drop the oldest finished jobs first, queued/running last
            finished = [job_id for job_id, job in self._jobs.items() if job.finished_at]
            for job_id in finished[: len(self._jobs) - self._max_jobs + 1]:
                del self._jobs[job_id]
        while len(self._jobs) >= self._max_jobs:
            self._jobs.popitem(last=False)
