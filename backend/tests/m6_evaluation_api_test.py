"""M6: evaluation service contract the web UI renders (offline: fake embedder / judge / matching).

Per-metric result shapes (boolean vs numeric vs heuristics), specification resolution, stale calibrations
over HTTP, heuristic selection, and the job lifecycle (validation, error state, report). Response timing,
timeouts and metric streaming are deliberately not pinned here.
"""
from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from m3_engine_test import SPEC, engine
from m3_support import BROKEN, DIAGRAM
from uml_generator.domains.contracts.evaluation import (
    DEFAULT_HEURISTICS,
    METRICS,
    EvaluationReport,
    EvaluationRequest,
    MetricId,
    MetricResult,
)
from uml_generator.services.evaluation import app as service

ITEM = "se2_exams_20200904"
WITH_REFERENCE = {"candidate": DIAGRAM, "source_item_id": ITEM, "reference": {"item_id": ITEM}}

BOOLEAN = ("syntax", "llm_judge_spec", "llm_judge_reference")
NUMERIC = ("codebleu", "embedding_spec", "embedding_reference", "graph_similarity")


@pytest.fixture
def client():
    service.set_engine(engine(embedding_model="embeddinggemma-2"))
    yield TestClient(service.app)
    service.set_engine(None)


def evaluate_metric(client: TestClient, metric: str, body: dict[str, Any] = WITH_REFERENCE) -> MetricResult:
    response = client.post(f"/v1/evaluate/{metric}", json=body)
    assert response.status_code == 200, response.text
    return MetricResult.model_validate(response.json())


def poll(client: TestClient, job_id: str) -> dict[str, Any]:
    for _ in range(200):
        job = client.get(f"/v1/evaluate/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


# --- per-metric shapes ------------------------------------------------------------------------------


def test_metric_ids_are_split_into_boolean_numeric_and_heuristics() -> None:
    assert set(BOOLEAN) | set(NUMERIC) | {"heuristics"} == {m.value for m in MetricId}


@pytest.mark.parametrize("metric", [m.value for m in MetricId])
def test_every_metric_reports_its_registry_family_mode_and_model(client, metric: str) -> None:
    result = evaluate_metric(client, metric)
    info = METRICS[MetricId(metric)]
    assert result.status.value == "ok" and result.error is None
    assert (result.metric.value, result.family, result.mode) == (metric, info.family, info.mode)
    assert result.calibration_status is not None
    if info.needs_judge:
        assert result.model == "fake-judge"
    elif info.needs_embedding:
        assert result.model == "embeddinggemma-2"
    else:
        assert result.model is None
    assert isinstance(result.details.get("elapsed_ms"), float)


@pytest.mark.parametrize("metric", BOOLEAN)
def test_boolean_metrics_carry_a_decision_and_a_0_1_raw_value(client, metric: str) -> None:
    result = evaluate_metric(client, metric)
    assert isinstance(result.decision, bool)
    assert result.raw_value == (1.0 if result.decision else 0.0)
    assert result.threshold is None and result.heuristics is None


def test_syntax_failure_is_a_false_decision_with_errors(client) -> None:
    result = evaluate_metric(client, "syntax", {"candidate": BROKEN})
    assert result.status.value == "ok" and result.decision is False and result.raw_value == 0.0
    assert result.details["errors"] and result.calibration_status.value == "not_applicable"


@pytest.mark.parametrize("metric", NUMERIC)
def test_numeric_metrics_carry_a_score_and_a_calibrated_decision(client, metric: str) -> None:
    result = evaluate_metric(client, metric)
    assert isinstance(result.raw_value, float) and -1.0 <= result.raw_value <= 1.0
    assert result.calibration_status.value == "calibrated" and result.calibration_id
    assert isinstance(result.threshold, float)
    assert result.decision is (result.raw_value >= result.threshold)
    assert result.pi in (0.0, 1.0) and result.heuristics is None
    if METRICS[MetricId(metric)].needs_reference:  # every base diagram is scored, the best one is reported
        assert result.details["reference_id"] in {r["reference_id"] for r in result.details["per_reference"]}


def test_heuristics_carry_values_and_no_decision(client) -> None:
    result = evaluate_metric(client, "heuristics")
    assert result.raw_value is None and result.decision is None and result.threshold is None and result.pi is None
    assert result.calibration_status.value == "not_applicable"
    assert [h.name for h in result.heuristics] == list(DEFAULT_HEURISTICS)
    assert all(h.label and h.direction and h.category for h in result.heuristics)


def test_heuristic_selection(client) -> None:
    one = evaluate_metric(client, "heuristics", {"candidate": DIAGRAM, "heuristics": ["num_components"]})
    assert [(h.name, h.value) for h in one.heuristics] == [("num_components", 3)]
    every = evaluate_metric(client, "heuristics", {"candidate": DIAGRAM, "heuristics": "all"})
    assert len(every.heuristics) > len(DEFAULT_HEURISTICS)
    unknown = client.post("/v1/evaluate/heuristics", json={"candidate": DIAGRAM, "heuristics": ["bogus"]})
    assert unknown.status_code == 422 and "bogus" in unknown.json()["detail"]


def test_unparseable_candidate_is_an_error_result_not_an_http_error(client) -> None:
    response = client.post("/v1/evaluate", json={"candidate": BROKEN, "specification": SPEC,
                                                 "metrics": ["syntax", "heuristics"]})
    assert response.status_code == 200
    by_id = {r["metric"]: r for r in response.json()["results"]}
    assert by_id["syntax"]["status"] == "ok" and by_id["syntax"]["decision"] is False
    assert by_id["heuristics"]["status"] == "error" and "does not parse" in by_id["heuristics"]["error"]


# --- specification resolution --------------------------------------------------------------------------


def test_specification_comes_from_the_source_item_when_not_given(client) -> None:
    from_item = evaluate_metric(client, "embedding_spec", {"candidate": DIAGRAM, "source_item_id": ITEM})
    explicit = evaluate_metric(client, "embedding_spec",
                               {"candidate": DIAGRAM, "source_item_id": ITEM, "specification": SPEC})
    neither = evaluate_metric(client, "embedding_spec", {"candidate": DIAGRAM})
    assert from_item.status.value == explicit.status.value == "ok"
    assert from_item.raw_value != explicit.raw_value  # the explicit specification wins over the item's
    assert neither.status.value == "skipped" and "specification" in neither.error


def test_report_echoes_the_request_and_keeps_the_requested_metric_order(client) -> None:
    body = {**WITH_REFERENCE, "metrics": ["heuristics", "syntax", "graph_similarity", "syntax"]}
    report = EvaluationReport.model_validate(client.post("/v1/evaluate", json=body).json())
    assert [r.metric.value for r in report.results] == ["heuristics", "syntax", "graph_similarity"]
    assert report.request == EvaluationRequest.model_validate(body)
    assert report.calibration_version and "llamacpp-gguf-embedding-embeddinggemma-2@" in report.calibration_version


def test_default_suite_depends_on_the_reference(client) -> None:
    without = client.post("/v1/evaluate", json={"candidate": DIAGRAM, "specification": SPEC}).json()
    assert all(not METRICS[MetricId(r["metric"])].needs_reference for r in without["results"])
    with_text = client.post("/v1/evaluate", json={"candidate": DIAGRAM, "specification": SPEC,
                                                  "reference": {"text": DIAGRAM}}).json()
    extrinsic = [r for r in with_text["results"] if METRICS[MetricId(r["metric"])].needs_reference]
    assert extrinsic and all(r["details"]["reference_id"] == "text" for r in extrinsic)
    assert all("per_reference" not in r["details"] for r in extrinsic)


# --- stale calibrations over HTTP ------------------------------------------------------------------------


def test_stale_calibration_over_http_has_raw_score_only() -> None:
    service.set_engine(engine(embedding_model="embeddinggemma-2", dataset_version=lambda: "ds-changed"))
    try:
        body = TestClient(service.app).post("/v1/evaluate", json={
            **WITH_REFERENCE, "metrics": ["embedding_spec", "graph_similarity", "syntax", "llm_judge_spec"],
        }).json()
    finally:
        service.set_engine(None)
    by_id = {r["metric"]: r for r in body["results"]}
    for metric in ("embedding_spec", "graph_similarity"):
        result = by_id[metric]
        assert result["calibration_status"] == "stale" and result["calibration_reason"], metric
        assert result["raw_value"] is not None and result["threshold"] is None
        assert result["decision"] is None and result["pi"] is None
        assert result["details"]["stale_threshold"] is not None and "Stale" in result["details"]["calibration_note"]
    # metrics without a dataset-bound calibration are unaffected
    assert by_id["syntax"]["calibration_status"] == "not_applicable" and by_id["syntax"]["decision"] is True
    assert by_id["llm_judge_spec"]["calibration_reason"] is None
    assert isinstance(by_id["llm_judge_spec"]["decision"], bool)


# --- jobs --------------------------------------------------------------------------------------------------


def test_job_validation_is_synchronous_and_creates_no_job(client) -> None:
    response = client.post("/v1/evaluate/jobs", json={"candidate": DIAGRAM, "reference": {"item_id": "nope"}})
    assert response.status_code == 422 and "Unknown dataset item" in response.json()["detail"]
    assert service.get_jobs()._jobs == {}


def test_job_lifecycle_until_done(client) -> None:
    body = {**WITH_REFERENCE, "metrics": ["syntax", "embedding_reference"]}
    submitted = client.post("/v1/evaluate/jobs", json=body)
    assert submitted.status_code == 202
    job = submitted.json()
    assert job["status"] in ("queued", "running", "done") and job["report"] is None and job["error"] is None
    assert job["created_at"] and job["finished_at"] is None

    done = poll(client, job["id"])
    assert done["status"] == "done" and done["error"] is None and done["finished_at"]
    report = EvaluationReport.model_validate(done["report"])
    assert [r.metric.value for r in report.results] == ["syntax", "embedding_reference"]
    assert report.request == EvaluationRequest.model_validate(body)
    assert poll(client, job["id"]) == done  # finished jobs stay readable


def test_failing_job_ends_in_error_without_leaking_endpoint_urls(client, monkeypatch) -> None:
    jobs = service.get_jobs()

    def boom(_request, **_kwargs):
        raise ConnectionError("HTTPConnectionPool(host='llm-internal', port=8080): http://llm-internal:8080/v1")

    monkeypatch.setattr(jobs._engine, "evaluate", boom)
    job = client.post("/v1/evaluate/jobs", json={"candidate": DIAGRAM}).json()
    failed = poll(client, job["id"])
    assert failed["status"] == "error" and failed["report"] is None and failed["finished_at"]
    assert failed["error"].startswith("ConnectionError") and "http://" not in failed["error"]


def test_jobs_are_independent(client) -> None:
    first = client.post("/v1/evaluate/jobs", json={"candidate": DIAGRAM, "metrics": ["syntax"]}).json()
    second = client.post("/v1/evaluate/jobs", json={"candidate": BROKEN, "metrics": ["syntax"]}).json()
    assert first["id"] != second["id"]
    a, b = poll(client, first["id"]), poll(client, second["id"])
    assert a["report"]["results"][0]["decision"] is True and b["report"]["results"][0]["decision"] is False
    assert a["report"]["request"]["candidate"] == DIAGRAM and b["report"]["request"]["candidate"] == BROKEN
