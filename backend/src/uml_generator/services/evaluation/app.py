"""Evaluation service (PLAN §3.1, M3): full suite and per-metric endpoints, calibration registry.

Endpoints:

- ``GET /v1/metrics``: the 8 metrics with requirements, calibration status for the default judge/embedding
  models and the calibrated models;
- ``POST /v1/evaluate``: the default suite (or the selected metrics), synchronous with per-metric timeouts;
- ``POST /v1/evaluate/{metric}``: one metric;
- ``POST /v1/evaluate/jobs`` + ``GET /v1/evaluate/jobs/{id}``: asynchronous evaluation without timeouts;
- ``GET /v1/calibrations`` (with entries) and ``POST /v1/calibrations/pi`` (aggregate π over decisions).

At startup (and every 10 min) the calibrations of the default embedding model and llama.cpp judge are checked
against the served model and the dataset, and recalibrated in the background when needed
(``evaluation_api/autocalibration.py``; state in ``GET /health``).

Only remote LLM/embedding access (``LLAMA_CPP_BASE_URL``); no model weights are loaded (PLAN §1.10). torch is
used for the graph-similarity matching only.

Run: ``uvicorn uml_generator.services.evaluation.app:app``.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Iterator

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from uml_generator.domains.capabilities import ModelCatalog, ModelRole
from uml_generator.domains.contracts.common import CalibrationBackend
from uml_generator.domains.contracts.evaluation import (
    EvaluationErrorData,
    EvaluationErrorEvent,
    EvaluationEvent,
    EvaluationJob,
    EvaluationReport,
    EvaluationRequest,
    MetricId,
    MetricResult,
    MetricsCatalog,
    PiRequest,
    PiResult,
    current_calibrations,
    find_calibration,
    metrics_catalog,
    stale_reason,
    rogan_gladen,
)
from uml_generator.evaluation_api.engine import EvaluationEngine, EvaluationInputError, JobStore
from uml_generator.services.common import create_service_app, get_model_catalog

_ENGINE: Any = None
_JOBS: Any = None
_CALIBRATOR: Any = None
_LOCK = threading.Lock()


def _health() -> tuple[str, dict[str, Any] | None]:
    """``ok``; with automatic recalibration on, its state (``evaluation_api/autocalibration.py``)."""
    calibrator = _CALIBRATOR
    return "ok", ({"auto_calibration": calibrator.status()} if calibrator is not None else None)


app = create_service_app(
    "evaluation",
    title="CompoGen evaluation service",
    description="Syntactic, semantic and structural metrics with calibrated decisions (PLAN §2.5).",
    health_status=_health,
)


def get_engine():
    """FastAPI dependency: the process-wide evaluation engine (created on first use)."""
    global _ENGINE
    with _LOCK:
        if _ENGINE is None:
            get_model_catalog()  # loads the project .env once
            _ENGINE = EvaluationEngine()
        return _ENGINE


def get_jobs():
    global _JOBS
    engine = get_engine()
    with _LOCK:
        if _JOBS is None:
            _JOBS = JobStore(engine)
        return _JOBS


def set_engine(engine: Any) -> None:
    """Replaces the engine (tests)."""
    global _ENGINE, _JOBS
    with _LOCK:
        _ENGINE = engine
        _JOBS = None


def _start_auto_calibration() -> None:
    """Startup hook: check the calibrations and recalibrate in the background when the configuration
    requires it (needs ``COMPOGEN_CALIBRATION_DIR``; ``COMPOGEN_AUTO_CALIBRATION=0`` turns it off)."""
    global _CALIBRATOR
    from uml_generator.evaluation_api.autocalibration import AutoCalibrator

    get_model_catalog()  # loads the project .env once
    with _LOCK:
        if _CALIBRATOR is None:
            _CALIBRATOR = AutoCalibrator.from_env()
        calibrator = _CALIBRATOR
    if calibrator is not None:
        calibrator.start()


def _shutdown() -> None:
    """Stops the engine's threads, the calibrator and the graph-similarity worker processes."""
    import sys

    if _CALIBRATOR is not None:
        _CALIBRATOR.stop(timeout=1.0)
    if _ENGINE is not None:
        _ENGINE.shutdown()
    if _JOBS is not None:
        _JOBS.shutdown()
    graph_pool = sys.modules.get("uml_generator.evaluation_api.graph_pool")  # torch only if it was used
    if graph_pool is not None:
        graph_pool.shutdown_graph_pool()


app.add_event_handler("startup", _start_auto_calibration)
app.add_event_handler("shutdown", _shutdown)


@app.exception_handler(EvaluationInputError)
async def _input_error(_request: Any, exc: EvaluationInputError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/v1/metrics", response_model=MetricsCatalog, tags=["evaluation"], summary="List the metrics")
def list_metrics(catalog: ModelCatalog = Depends(get_model_catalog)) -> MetricsCatalog:
    """The metrics, with calibration statuses for the catalog's default judge and embedding models."""
    judge = catalog.default(ModelRole.JUDGE)
    embedding = catalog.default(ModelRole.EMBEDDING)
    from uml_generator.domains.model_identity import served_model_identity
    from uml_generator.storage.dataset_version import current_dataset_version

    embedding_model = embedding.model if embedding else None
    llamacpp_judge = judge.model if judge and (not judge.model_host or judge.model_host.value == "llamacpp") else None

    def identity(model: str) -> dict | None:  # served identity of the llama.cpp models only
        # upstream=False: this endpoint answers every page load (loadCatalog) — a status badge must
        # never start a model through llama-swap's pass-through (see domains/model_identity.py).
        return served_model_identity(model, upstream=False) if model in (embedding_model, llamacpp_judge) else None

    return metrics_catalog(
        judge_model=judge.model if judge else None,
        embedding_model=embedding_model,
        model_identity=identity,
        dataset_version=current_dataset_version(),
    )


@app.post(
    "/v1/evaluate",
    response_model=EvaluationReport,
    responses={200: {
        "description": "An EvaluationReport (JSON), or with `Accept: text/event-stream` an SSE stream of "
        "`started`, one `metric` per metric as it finishes, and a final `report` or `error` (schema: "
        "`EvaluationEvent`).",
        "content": {"text/event-stream": {"schema": {"type": "string"}}},
    }},
    tags=["evaluation"],
    summary="Run the selected metrics (default suite when none are selected)",
)
def evaluate(body: EvaluationRequest, request: Request, engine: Any = Depends(get_engine)) -> Any:
    """Runs the metrics concurrently; a metric over the per-metric timeout is reported as an error.

    With ``Accept: text/event-stream`` each metric is sent as soon as it finishes (``EvaluationEvent``)."""
    if SSE_MEDIA_TYPE in request.headers.get("accept", ""):
        resolved = engine.resolve(body)  # input errors -> 422 before the stream starts
        return StreamingResponse(
            encode_sse(_guard(engine.stream(body, resolved))),
            media_type=SSE_MEDIA_TYPE,
            headers={"cache-control": "no-cache, no-transform", "x-accel-buffering": "no"},
        )
    return engine.evaluate(body)


SSE_MEDIA_TYPE = "text/event-stream"
logger = logging.getLogger(__name__)


def encode_sse(events: Iterator[EvaluationEvent]) -> Iterator[str]:
    """``id`` / ``event`` / ``data`` frames, as the generation service."""
    for index, event in enumerate(events, start=1):
        payload = json.dumps(event.model_dump(mode="json"), ensure_ascii=False)
        yield f"id: {index}\nevent: {event.type}\ndata: {payload}\n\n"


def _guard(events: Iterator[EvaluationEvent]) -> Iterator[EvaluationEvent]:
    """Ends the stream with an ``error`` event instead of a broken connection."""
    try:
        yield from events
    except Exception as exc:  # noqa: BLE001 - reported as an error event
        logger.warning("Evaluation stream failed: %s", type(exc).__name__)
        yield EvaluationErrorEvent(data=EvaluationErrorData(
            message="The evaluation failed.", error_type=type(exc).__name__, status_code=500))
    finally:
        events.close()


@app.post(
    "/v1/evaluate/jobs",
    response_model=EvaluationJob,
    status_code=202,
    tags=["evaluation"],
    summary="Start an asynchronous evaluation",
)
def submit_job(body: EvaluationRequest, jobs: Any = Depends(get_jobs)) -> EvaluationJob:
    return jobs.submit(body)


@app.get("/v1/evaluate/jobs/{job_id}", response_model=EvaluationJob, tags=["evaluation"], summary="Poll a job")
def get_job(job_id: str, jobs: Any = Depends(get_jobs)) -> EvaluationJob:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown or expired job: {job_id}")
    return job


@app.post(
    "/v1/evaluate/{metric}",
    response_model=MetricResult,
    tags=["evaluation"],
    summary="Run a single metric",
)
def evaluate_metric(metric: MetricId, body: EvaluationRequest, engine: Any = Depends(get_engine)) -> MetricResult:
    return engine.evaluate_metric(metric, body)


@app.get("/v1/calibrations", tags=["evaluation"], summary="Calibration sets with their entries")
def list_calibrations() -> list[dict[str, Any]]:
    """Every entry carries ``calibration_status`` (``calibrated`` / ``stale``) and ``calibration_reason``,
    checked against the current dataset version and, for ``llamacpp-gguf`` entries, the served model identity."""
    from uml_generator.domains.model_identity import served_model_identity
    from uml_generator.storage.dataset_version import current_dataset_version

    version = current_dataset_version()

    def entry(e: Any) -> dict[str, Any]:
        # upstream=False: status listing only — never start a model through the pass-through.
        identity = (
            served_model_identity(e.model, upstream=False)
            if e.backend == CalibrationBackend.LLAMACPP_GGUF
            else None
        )
        reason = stale_reason(e, model_identity=identity, dataset_version=version)
        return {**e.model_dump(mode="json"), "calibration_status": "stale" if reason else "calibrated",
                "calibration_reason": reason}

    return [
        {**c.model_dump(mode="json"), "current_dataset_version": version, "entries": [entry(e) for e in c.entries]}
        for c in current_calibrations()
    ]


@app.post("/v1/calibrations/pi", response_model=PiResult, tags=["evaluation"], summary="Aggregate π over decisions")
def aggregate_pi(body: PiRequest) -> PiResult:
    """π = clip((rate − FPR)/(TPR − FPR), 0, 1) on the acceptance rate of a set of diagrams (409 when the
    calibration is stale)."""
    found = find_calibration(body.metric, model=body.model, backend=body.backend, dataset=body.dataset)
    if found is None:
        raise HTTPException(status_code=404, detail="No calibration for this metric/model/backend/dataset.")
    calibration, entry = found
    from uml_generator.domains.model_identity import served_model_identity
    from uml_generator.storage.dataset_version import current_dataset_version

    identity = served_model_identity(entry.model) if entry.backend == CalibrationBackend.LLAMACPP_GGUF else None
    reason = stale_reason(entry, model_identity=identity, dataset_version=current_dataset_version())
    if reason:  # no π from a stale calibration (same rule as the engine)
        raise HTTPException(status_code=409, detail=f"Stale calibration: {reason}.")
    if body.decisions is not None:
        rate, n = sum(body.decisions) / len(body.decisions), len(body.decisions)
    else:
        rate, n = body.acceptance_rate, None
    return PiResult(
        metric=body.metric, acceptance_rate=rate, n=n, pi=rogan_gladen(rate, entry.tpr, entry.fpr),
        calibration_id=calibration.id, calibration=entry,
    )
