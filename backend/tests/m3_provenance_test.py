"""Calibration provenance: dataset version, served model identity and the `stale` status."""
from __future__ import annotations

import pytest

from fastapi.testclient import TestClient

from m3_engine_test import SPEC, engine
from m3_support import DIAGRAM
from uml_generator.domains.contracts.common import CalibrationStatus
from uml_generator.domains.contracts.evaluation import (
    CALIBRATIONS,
    EvaluationRequest,
    MetricId,
    calibration_lookup,
    find_calibration,
    metrics_catalog,
)
from uml_generator.domains.model_identity import (
    ServedIdentityProvider,
    compare_identities,
    identity_from_models_entry,
)
from uml_generator.storage.dataset_store import DatasetItem, DiagramReference
from uml_generator.storage.dataset_version import current_dataset_version, dataset_version

MODEL = "embeddinggemma-2"
IDENTITY = {"served_model": MODEL, "file": "embeddinggemma-300M-Q8_0.gguf", "quantization": "Q8_0", "n_params": 300}


def _entry(**update):
    _, entry = find_calibration(MetricId.EMBEDDING_SPEC, model=MODEL, backend="llamacpp-gguf")
    return entry.model_copy(update=update)


def _lookup(entry, **kwargs):
    from uml_generator.domains.contracts.evaluation import CalibrationInfo

    info = CalibrationInfo(id="t", description="t", metrics=[entry.metric], entries=[entry])
    return calibration_lookup(MetricId.EMBEDDING_SPEC, model=MODEL, calibrations=(info,), **kwargs)


# --- dataset version -----------------------------------------------------------------------------------


def _item(spec: str = "spec", tag: str = "base", content: str = "@startuml\n@enduml") -> DatasetItem:
    return DatasetItem("ds", "a", spec, [DiagramReference(content, 0, tag), DiagramReference("x", 1, "rename")])


def test_dataset_version_is_deterministic_and_content_sensitive() -> None:
    base = dataset_version([_item()])
    assert base.startswith("ds1-") and base == dataset_version([_item()])
    reordered = DatasetItem("ds", "a", "spec", list(reversed(_item().diagrams)))
    assert dataset_version([reordered]) == base
    assert dataset_version([_item(spec="spec!")]) != base
    assert dataset_version([_item(tag="shuffle")]) != base  # calibration role (label) change
    assert dataset_version([_item(content="@startuml\nA\n@enduml")]) != base


def test_shipped_llamacpp_calibrations_match_the_current_dataset() -> None:
    current = current_dataset_version()
    assert current is not None
    for calibration in CALIBRATIONS:
        for entry in calibration.entries:
            if calibration.id.startswith("llamacpp-gguf"):
                assert entry.dataset_version == current and entry.code_version
            else:  # ICSA: data changed after the run, explained in the provenance note
                assert entry.dataset_version is None and calibration.provenance_note


# --- model identity -----------------------------------------------------------------------------------


def test_identity_from_llama_server_and_llama_swap_entries() -> None:
    server = identity_from_models_entry({
        "id": "qwen3.5-9b", "owned_by": "llamacpp", "created": 1,
        "meta": {"n_params": 9_000_000_000, "size": 5_000_000_000, "n_embd": 4096, "n_vocab": 151_000,
                 "model_path": "/models/secret/Qwen3.5-9B-Q4_K_M.gguf"},
    })
    assert server == {"served_model": "qwen3.5-9b", "file": "Qwen3.5-9B-Q4_K_M.gguf", "quantization": "Q4_K_M",
                      "n_params": 9_000_000_000, "size_bytes": 5_000_000_000, "n_embd": 4096, "n_vocab": 151_000}
    swap = identity_from_models_entry({"id": "qwen3.5-9b", "owned_by": "llama-swap", "created": 2})
    assert swap == {"served_model": "qwen3.5-9b"}
    assert compare_identities(server, swap) is None  # only common fields are compared
    other = {**server, "quantization": "Q8_0"}
    assert "quantization" in compare_identities(server, other)


def test_identity_provider_caches_and_tolerates_failures() -> None:
    calls = []

    def fetch():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("model discovery failed: ConnectionError")
        return [{"id": MODEL, "meta": {"n_params": 300}}]

    provider = ServedIdentityProvider(fetch, ttl=60, failure_ttl=0)
    assert provider(MODEL) is None
    assert provider(MODEL) == {"served_model": MODEL, "n_params": 300}
    assert provider("unknown") is None and len(calls) == 2


def test_identity_is_completed_from_the_model_server_when_llama_swap_lists_ids_only() -> None:
    calls: list[str] = []

    def details(model: str):
        calls.append(model)
        if model == "plain":
            raise RuntimeError("model details failed: HTTPError")  # no pass-through: base identity only
        return {"served_model": "unsloth/X-GGUF:Q8_0", "file": "X-Q8_0.gguf", "quantization": "Q8_0",
                "size_bytes": 10}

    provider = ServedIdentityProvider(lambda: [{"id": MODEL}, {"id": "plain"}], ttl=60, failure_ttl=60,
                                      details=details)
    assert provider(MODEL) == {"served_model": MODEL, "file": "X-Q8_0.gguf", "quantization": "Q8_0",
                               "size_bytes": 10}
    assert provider("plain") == {"served_model": "plain"}
    provider(MODEL), provider("plain")
    assert calls == [MODEL, "plain"]  # cached per model, failures too


def test_entries_that_already_report_a_file_are_not_completed() -> None:
    def details(model: str):
        raise AssertionError("not called")

    provider = ServedIdentityProvider(lambda: [{"id": MODEL, "meta": {"model_path": "/m/X-Q4_K_M.gguf"}}],
                                      details=details)
    assert provider(MODEL)["file"] == "X-Q4_K_M.gguf"


def test_base_identity_never_asks_the_model_server() -> None:
    # upstream=False (read-only status paths): completing the identity through the model's server
    # would start the model if it isn't loaded — a status badge must never do that.
    def details(model: str):
        raise AssertionError("upstream details must not be fetched")

    provider = ServedIdentityProvider(lambda: [{"id": MODEL}, {"id": "plain"}], ttl=60, failure_ttl=60,
                                      details=details)
    assert provider(MODEL, upstream=False) == {"served_model": MODEL}
    assert provider("plain", upstream=False) == {"served_model": "plain"}
    # entries that already report a file need no completion either way
    provider2 = ServedIdentityProvider(lambda: [{"id": MODEL, "meta": {"model_path": "/m/X-Q4_K_M.gguf"}}],
                                       details=details)
    assert provider2(MODEL, upstream=False)["file"] == "X-Q4_K_M.gguf"


def test_upstream_details_from_llama_swap(monkeypatch: pytest.MonkeyPatch) -> None:
    from uml_generator.domains import model_identity

    class Response:
        def __init__(self, status: int, payload: dict):
            self.status_code, self._payload = status, payload

        def json(self):
            return self._payload

    seen: list[str] = []

    def get(url: str, headers: dict, timeout: float):
        seen.append(url)
        if url.endswith("/upstream/qwen3.5-9b/v1/models"):
            return Response(200, {"data": [{"id": "unsloth/Qwen3.5-9B-GGUF:Q8_0",
                                            "meta": {"ftype": "Q8_0", "size": 9, "n_params": 8}}]})
        if url.endswith("/upstream/qwen3.5-9b/props"):
            return Response(200, {"model_path": "/srv/models/secret/Qwen3.5-9B-Q8_0.gguf"})
        return Response(404, {})

    import requests
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setenv("LLAMA_CPP_BASE_URL", "http://swap.example:8080/v1")
    assert model_identity._fetch_upstream_from_env("qwen3.5-9b") == {
        "file": "Qwen3.5-9B-Q8_0.gguf", "quantization": "Q8_0", "size_bytes": 9, "n_params": 8}
    assert seen[0] == "http://swap.example:8080/upstream/qwen3.5-9b/v1/models"
    assert model_identity._fetch_upstream_from_env("other") is None
    monkeypatch.setenv(model_identity.UPSTREAM_ENV, "0")
    assert model_identity._fetch_upstream_from_env("qwen3.5-9b") is None


# --- stale rule --------------------------------------------------------------------------------------


def test_match_is_calibrated() -> None:
    entry = _entry(model_identity=IDENTITY, dataset_version="ds1-aaaa")
    status, found, reason = _lookup(entry, model_identity=dict(IDENTITY), dataset_version="ds1-aaaa")
    assert status == CalibrationStatus.CALIBRATED and found and reason is None


def test_model_identity_mismatch_is_stale() -> None:
    entry = _entry(model_identity=IDENTITY, dataset_version="ds1-aaaa")
    status, found, reason = _lookup(
        entry, model_identity={**IDENTITY, "file": "embeddinggemma-300M-F16.gguf", "quantization": "F16"},
        dataset_version="ds1-aaaa",
    )
    assert status == CalibrationStatus.STALE and found
    assert "served model changed" in reason and "Q8_0" in reason and "recalibration needed" in reason


def test_dataset_version_mismatch_is_stale() -> None:
    status, _, reason = _lookup(_entry(dataset_version="ds1-aaaa"), dataset_version="ds1-bbbb")
    assert status == CalibrationStatus.STALE and "dataset version changed (ds1-aaaa -> ds1-bbbb)" in reason


def test_unknown_identity_or_version_is_never_stale() -> None:
    known = _entry(model_identity=IDENTITY, dataset_version="ds1-aaaa")
    assert _lookup(known, model_identity=None, dataset_version=None)[0] == CalibrationStatus.CALIBRATED
    unknown = _entry(model_identity=None, dataset_version=None)
    assert _lookup(unknown, model_identity=IDENTITY, dataset_version="ds1-bbbb")[0] == CalibrationStatus.CALIBRATED


# --- engine / API ------------------------------------------------------------------------------------


def _embedding_result(**engine_kwargs):
    report = engine(embedding_model=MODEL, **engine_kwargs).evaluate(EvaluationRequest(
        candidate=DIAGRAM, specification=SPEC, metrics=[MetricId.EMBEDDING_SPEC],
    ))
    return report.results[0]


def test_engine_reports_stale_without_decision_or_pi() -> None:
    result = _embedding_result(dataset_version=lambda: "ds1-other")
    assert result.calibration_status == CalibrationStatus.STALE and not result.provisional
    assert result.raw_value is not None and result.threshold is None
    assert result.decision is None and result.pi is None
    assert "dataset version changed" in result.calibration_reason
    assert result.details["stale_threshold"] is not None and result.calibration_id


def test_engine_calibrated_with_current_dataset_and_unknown_identity() -> None:
    result = _embedding_result(identity_provider=lambda model: None)
    assert result.calibration_status == CalibrationStatus.CALIBRATED and result.calibration_reason is None
    assert result.decision is not None


def test_metrics_catalog_and_calibrations_endpoint_expose_status(monkeypatch) -> None:
    catalog = metrics_catalog(embedding_model=MODEL, dataset_version="ds1-other")
    info = next(m for m in catalog.metrics if m.id == MetricId.EMBEDDING_SPEC)
    assert info.calibration_status == CalibrationStatus.STALE and "dataset version" in info.calibration_reason

    from uml_generator.services.evaluation import app as evaluation_app
    from uml_generator.storage import dataset_version as dv

    monkeypatch.setattr(dv, "_current", "ds1-other")
    monkeypatch.setattr(dv, "_current_loaded", True)
    sets = TestClient(evaluation_app.app).get("/v1/calibrations").json()
    llamacpp = next(s for s in sets if s["id"] == "llamacpp-gguf-embedding-embeddinggemma-2")
    assert llamacpp["current_dataset_version"] == "ds1-other"
    assert all(e["calibration_status"] == "stale" for e in llamacpp["entries"])
    icsa = next(s for s in sets if s["id"] == "icsa2027-embedding")
    assert all(e["calibration_status"] == "calibrated" and e["calibration_reason"] is None for e in icsa["entries"])
    pi = lambda backend, model: TestClient(evaluation_app.app).post(  # noqa: E731
        "/v1/calibrations/pi",
        json={"metric": "embedding_spec", "model": model, "backend": backend, "acceptance_rate": 0.5},
    )
    stale = pi("llamacpp-gguf", MODEL)
    assert stale.status_code == 409 and "dataset version" in stale.json()["detail"]
    assert pi("st-hf", "Qwen/Qwen3-Embedding-4B").status_code == 200  # ICSA: dataset version unknown


def test_status_endpoints_ask_identity_without_starting_models(monkeypatch) -> None:
    # /v1/metrics answers every frontend page load and /v1/calibrations lists the calibration
    # status; neither may complete the served identity through llama-swap's pass-through — that
    # request starts the judge/embedding models just to render a status badge.
    from uml_generator.domains import model_identity
    from uml_generator.services.evaluation import app as evaluation_app

    recorded: list[tuple[str | None, bool]] = []

    def fake(model, *, upstream=True):
        recorded.append((model, upstream))
        return None

    monkeypatch.setattr(model_identity, "served_model_identity", fake)
    client = TestClient(evaluation_app.app)
    assert client.get("/v1/metrics").status_code == 200
    assert client.get("/v1/calibrations").status_code == 200
    assert recorded, "the status endpoints never queried the identity"
    assert all(upstream is False for _, upstream in recorded), recorded
