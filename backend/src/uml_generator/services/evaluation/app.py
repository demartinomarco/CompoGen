"""Evaluation service (PLAN §3.1, M3): full suite and per-metric endpoints, calibration registry.

Skeleton: ``/health``, ``GET /v1/metrics`` (registry + calibration status of the default models) and typed placeholders.

Run: ``uvicorn uml_generator.services.evaluation.app:app``.
"""
from __future__ import annotations

from uml_generator.domains.contracts.evaluation import (
    EvaluationReport,
    EvaluationRequest,
    MetricId,
    MetricResult,
    MetricsCatalog,
    metrics_catalog,
)
from fastapi import Depends

from uml_generator.domains.capabilities import ModelCatalog, ModelRole
from uml_generator.services.common import NOT_IMPLEMENTED, create_service_app, get_model_catalog, not_implemented

app = create_service_app(
    "evaluation",
    title="CompoGen evaluation service",
    description="Syntactic, semantic and structural metrics with calibrated decisions (PLAN §2.5).",
)


@app.get("/v1/metrics", response_model=MetricsCatalog, tags=["evaluation"], summary="List the metrics")
def list_metrics(catalog: ModelCatalog = Depends(get_model_catalog)) -> MetricsCatalog:
    """The metrics, with calibration statuses for the catalog's default judge and embedding models."""
    judge = catalog.default(ModelRole.JUDGE)
    embedding = catalog.default(ModelRole.EMBEDDING)
    return metrics_catalog(
        judge_model=judge.model if judge else None,
        embedding_model=embedding.model if embedding else None,
    )


@app.post(
    "/v1/evaluate",
    response_model=EvaluationReport,
    responses=NOT_IMPLEMENTED,
    tags=["evaluation"],
    summary="Run the selected metrics (default suite when none are selected)",
)
def evaluate(body: EvaluationRequest) -> EvaluationReport:
    not_implemented("M3")


@app.post(
    "/v1/evaluate/{metric}",
    response_model=MetricResult,
    responses=NOT_IMPLEMENTED,
    tags=["evaluation"],
    summary="Run a single metric",
)
def evaluate_metric(metric: MetricId, body: EvaluationRequest) -> MetricResult:
    not_implemented("M3")
