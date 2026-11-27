"""M3: optional live check of the evaluation service against the owner's endpoint (COMPOGEN_LIVE_TESTS=1).

Runs the default suite with a dataset reference through the real remote judge and embedder (secrets are never
printed), with reduced graph-matching steps to keep it short.
"""
from __future__ import annotations

import os

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1"),
]


def test_live_default_suite() -> None:
    from fastapi.testclient import TestClient

    from uml_generator.env import load_project_env
    from uml_generator.evaluation_api.engine import find_item
    from uml_generator.services.evaluation import app as service
    from uml_generator.storage.dataset_store import get_dataset_store

    load_project_env()
    if not os.environ.get("LLAMA_CPP_BASE_URL"):
        pytest.skip("LLAMA_CPP_BASE_URL is not set")
    service.set_engine(None)
    candidate = next(d.content for d in find_item(get_dataset_store(), "se2_exams_20200904").diagrams
                     if d.make_diagram_id() == "v0_base")
    body = TestClient(service.app).post("/v1/evaluate", json={
        "candidate": candidate, "source_item_id": "se2_exams_20200904",
        "reference": {"item_id": "se2_exams_20200904", "diagram_id": "v1_base"},
        "options": {"graph_similarity_steps": 500, "metric_timeout_seconds": 300},
    }).json()
    by_id = {r["metric"]: r for r in body["results"]}
    for metric, result in by_id.items():
        assert result["status"] == "ok", (metric, result.get("error"))
        print(metric, result["raw_value"], result["decision"], result["calibration_status"], result["details"].get("elapsed_ms"))
    assert by_id["syntax"]["decision"] is True
    assert by_id["embedding_spec"]["model"] == "embeddinggemma-2"
    assert by_id["embedding_spec"]["calibration_status"] == "calibrated"
    assert by_id["llm_judge_spec"]["decision"] is not None
