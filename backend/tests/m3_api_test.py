"""M3: evaluation service endpoints (engine with mocked embedder / judge / matching)."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from m3_engine_test import engine
from m3_support import DIAGRAM
from uml_generator.services.evaluation import app as service


@pytest.fixture
def client():
    service.set_engine(engine(embedding_model="embeddinggemma-2"))
    yield TestClient(service.app)
    service.set_engine(None)


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["service"] == "evaluation"


def test_evaluate_default_suite_with_reference(client: TestClient) -> None:
    body = client.post("/v1/evaluate", json={
        "candidate": DIAGRAM, "source_item_id": "se2_exams_20200904",
        "reference": {"item_id": "se2_exams_20200904", "diagram_id": "v0_base"},
    }).json()
    ids = [r["metric"] for r in body["results"]]
    assert ids == ["syntax", "embedding_spec", "llm_judge_spec", "embedding_reference", "llm_judge_reference",
                   "graph_similarity", "heuristics"]
    by_id = {r["metric"]: r for r in body["results"]}
    assert by_id["embedding_spec"]["calibration_status"] == "calibrated"
    assert by_id["embedding_spec"]["threshold"] is not None and by_id["embedding_spec"]["pi"] in (0.0, 1.0)
    assert len(by_id["heuristics"]["heuristics"]) == 11
    assert body["id"] and body["created_at"] and body["calibration_version"]


def test_evaluate_one_metric(client: TestClient) -> None:
    body = client.post("/v1/evaluate/syntax", json={"candidate": DIAGRAM}).json()
    assert body["metric"] == "syntax" and body["decision"] is True
    assert client.post("/v1/evaluate/bogus", json={"candidate": DIAGRAM}).status_code == 422


def test_input_errors_are_422(client: TestClient) -> None:
    response = client.post("/v1/evaluate", json={"candidate": DIAGRAM, "reference": {"item_id": "nope"}})
    assert response.status_code == 422 and "Unknown dataset item" in response.json()["detail"]
    assert client.post("/v1/evaluate", json={"candidate": ""}).status_code == 422
    assert client.post("/v1/evaluate", json={"candidate": DIAGRAM, "options": {"graph_similarity_steps": 10}}).status_code == 422


def test_jobs(client: TestClient) -> None:
    response = client.post("/v1/evaluate/jobs", json={"candidate": DIAGRAM, "metrics": ["syntax", "heuristics"]})
    assert response.status_code == 202
    job_id = response.json()["id"]
    for _ in range(100):
        job = client.get(f"/v1/evaluate/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert job["status"] == "done" and len(job["report"]["results"]) == 2
    assert client.get("/v1/evaluate/jobs/unknown").status_code == 404


def test_metrics_catalog_lists_calibrated_models(client: TestClient) -> None:
    body = client.get("/v1/metrics").json()
    by_id = {m["id"]: m for m in body["metrics"]}
    assert by_id["graph_similarity"]["needs_reference"] is True
    assert "embeddinggemma-2" in by_id["embedding_spec"]["calibrated_models"]
    assert "Qwen/Qwen3-Embedding-4B" not in by_id["embedding_spec"]["calibrated_models"]  # st-hf only
    assert by_id["syntax"]["calibrated_models"] == []
    assert {c["id"] for c in body["calibrations"]} >= {"icsa2027-embedding", "llamacpp-gguf-embedding-embeddinggemma-2"}


def test_calibrations_and_aggregate_pi(client: TestClient) -> None:
    sets = client.get("/v1/calibrations").json()
    icsa = next(c for c in sets if c["id"] == "icsa2027-embedding")
    assert icsa["backend"] == "st-hf" and icsa["entries"]
    body = client.post("/v1/calibrations/pi", json={
        "metric": "embedding_spec", "model": "Qwen/Qwen3-Embedding-4B", "backend": "st-hf",
        "decisions": [True, True, False, False],
    }).json()
    tpr, fpr = 0.8421052631578947, 0.012519561815336422
    assert body["acceptance_rate"] == 0.5 and body["pi"] == pytest.approx((0.5 - fpr) / (tpr - fpr))
    assert client.post("/v1/calibrations/pi", json={"metric": "embedding_spec", "model": "x", "acceptance_rate": 0.3}).status_code == 404
    assert client.post("/v1/calibrations/pi", json={"metric": "syntax", "acceptance_rate": 0.3, "decisions": [True]}).status_code == 422
