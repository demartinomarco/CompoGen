"""Admin model management (``GET/PATCH /v1/admin/models``, ``GET/POST /v1/admin/models/probe``):
the admin plane lists the full catalog, the user plane (``/v1/models``, ``/v1/capabilities``) hides
the ``visible: false`` models, updates are written to the overlay file, and the capability check runs
in the background (one at a time, refusing edits while it runs). No network: discovery is off (the
conftest isolates the catalog) and the probe's write-back is faked where the run itself is tested."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from m5_support import admin_headers, make_client, make_user
from uml_generator.domains import capabilities
from uml_generator.domains.capability_probe import ProbeReport
from uml_generator.services.api import probe_runs

OVERLAY: dict[str, Any] = {
    "version": 2,
    "defaults": {"generation_model": "qwen3.5-9b", "judge_model": "qwen3.5-9b",
                 "embedding_model": "embeddinggemma-2"},
    "discovery": {"ttl_seconds": 300, "embedding_patterns": ["*embed*"], "exclude_patterns": ["*asr*"]},
    "models": [
        {"model": "qwen3.5-9b", "group": "qwen", "name": "Qwen 3.5 9B", "supports_thinking": True,
         "prompt_formats": ["chat", "text"], "context_size": 262144},
        {"model": "glm-ocr", "group": "glm", "name": "GLM OCR", "visible": False,
         "prompt_formats": ["chat"]},
        {"model": "embeddinggemma-2", "group": "gemma", "name": "EmbeddingGemma 2", "embedding": True},
    ],
}


@pytest.fixture
def overlay_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "models.json"
    path.write_text(json.dumps(OVERLAY), encoding="utf-8")
    monkeypatch.setenv(capabilities.MODELS_PATH_ENV, str(path))
    return path


@pytest.fixture(autouse=True)
def _fresh_probe_state() -> Any:
    """The probe run state is process-global (like the catalog provider the conftest resets):
    every test starts without a previous run."""
    probe_runs._run = None  # noqa: SLF001 - test isolation for the module-global run state
    probe_runs._thread = None  # noqa: SLF001
    yield
    probe_runs._run = None  # noqa: SLF001
    probe_runs._thread = None  # noqa: SLF001


def wait_for_finished(timeout: float = 5.0) -> Any:
    """Poll the probe run until it leaves the running state (the worker is a thread)."""
    deadline = time.monotonic() + timeout
    status = probe_runs.status()
    while status is not None and status.state == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
        status = probe_runs.status()
    return status


# --- the admin plane vs the user plane -------------------------------------------------------------------


def test_admin_models_requires_admin(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    assert client.get("/v1/admin/models").status_code == 401
    user = make_user(client, "user")
    assert client.get("/v1/admin/models", headers=user).status_code == 403
    response = client.get("/v1/admin/models", headers=admin_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    # The admin plane lists everything, hidden models included, plus the catalog status.
    assert {m["model"] for m in body["models"]} == {"qwen3.5-9b", "glm-ocr", "embeddinggemma-2"}
    assert body["status"]["source"] == "overlay"
    assert body["probe"] is None


def test_user_plane_hides_the_hidden_models(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    models = client.get("/v1/models").json()
    assert {m["model"] for m in models} == {"qwen3.5-9b", "embeddinggemma-2"}
    generation = client.get("/v1/models", params={"role": "generation"}).json()
    assert {m["model"] for m in generation} == {"qwen3.5-9b"}
    embedding = client.get("/v1/models", params={"role": "embedding"}).json()
    assert {m["model"] for m in embedding} == {"embeddinggemma-2"}
    caps = client.get("/v1/capabilities").json()
    assert {m["model"] for m in caps["models"]} == {"qwen3.5-9b", "embeddinggemma-2"}
    # The defaults still resolve from the full catalog (qwen3.5-9b is the configured default).
    assert caps["defaults"]["generation"]["model"] == "qwen3.5-9b"


# --- PATCH ---------------------------------------------------------------------------------------------


def test_patch_visibility_and_display_name(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    headers = admin_headers(client)
    response = client.patch("/v1/admin/models/qwen3.5-9b",
                            json={"visible": False, "display_name": "Qwen (main)"}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["visible"] is False and body["display_name"] == "Qwen (main)"
    # Written to the overlay file...
    raw = json.loads(overlay_path.read_text(encoding="utf-8"))
    stored = next(m for m in raw["models"] if m["model"] == "qwen3.5-9b")
    assert stored["visible"] is False and stored["display_name"] == "Qwen (main)"
    # ...and live on the next read: the user plane drops it, the admin plane keeps it.
    assert "qwen3.5-9b" not in {m["model"] for m in client.get("/v1/models").json()}
    assert "qwen3.5-9b" not in {m["model"] for m in client.get("/v1/capabilities").json()["models"]}
    admin = client.get("/v1/admin/models", headers=headers).json()
    assert "qwen3.5-9b" in {m["model"] for m in admin["models"]}
    # A null value removes the field again (the catalog default applies).
    response = client.patch("/v1/admin/models/qwen3.5-9b", json={"display_name": None}, headers=headers)
    assert response.json()["display_name"] is None
    raw = json.loads(overlay_path.read_text(encoding="utf-8"))
    stored = next(m for m in raw["models"] if m["model"] == "qwen3.5-9b")
    assert "display_name" not in stored and stored["visible"] is False


def test_patch_capability_flags_and_context(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    headers = admin_headers(client)
    response = client.patch("/v1/admin/models/qwen3.5-9b",
                            json={"supports_tools": True, "supports_gcd": False, "context_size": 32768,
                                  "notes": "admin note", "group": "qwen-main",
                                  "quantization": "Q4_K_XL"}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["supports_tools"] is True and body["supports_gcd"] is False
    assert body["context_size"] == 32768 and body["notes"] == "admin note" and body["group"] == "qwen-main"
    assert body["quantization"] == "Q4_K_XL"
    raw = json.loads(overlay_path.read_text(encoding="utf-8"))
    stored = next(m for m in raw["models"] if m["model"] == "qwen3.5-9b")
    assert stored["supports_tools"] is True and stored["supports_gcd"] is False
    assert stored["context_size"] == 32768 and stored["notes"] == "admin note"
    assert stored["quantization"] == "Q4_K_XL"
    # informational field: null removes it again
    response = client.patch("/v1/admin/models/qwen3.5-9b", json={"quantization": None}, headers=headers)
    assert response.json()["quantization"] is None
    raw = json.loads(overlay_path.read_text(encoding="utf-8"))
    stored = next(m for m in raw["models"] if m["model"] == "qwen3.5-9b")
    assert "quantization" not in stored


def test_patch_unknown_model_is_404(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    response = client.patch("/v1/admin/models/nope", json={"visible": False},
                            headers=admin_headers(client))
    assert response.status_code == 404


def test_patch_requires_admin(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    user = make_user(client, "user")
    assert client.patch("/v1/admin/models/qwen3.5-9b", json={"visible": False},
                        headers=user).status_code == 403


def test_patch_invalid_update_is_422_and_leaves_the_file(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    headers = admin_headers(client)
    before = overlay_path.read_text(encoding="utf-8")
    # The contract rejects it (ge=1)...
    assert client.patch("/v1/admin/models/qwen3.5-9b", json={"context_size": 0},
                        headers=headers).status_code == 422
    # ...and the resolver rejects what the contract cannot see (empty formats for a generation model).
    response = client.patch("/v1/admin/models/qwen3.5-9b", json={"prompt_formats": []}, headers=headers)
    assert response.status_code == 422, response.text
    assert overlay_path.read_text(encoding="utf-8") == before


# --- the capability check ------------------------------------------------------------------------------


def test_probe_run_without_an_endpoint_reports_the_error(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    headers = admin_headers(client)
    # The default run has nothing to do (every model of the fixture overlay is verified) ...
    assert client.post("/v1/admin/models/probe", json={}, headers=headers).status_code == 202
    status = wait_for_finished()
    assert status is not None and status.state == "finished"
    assert status.error is None and status.note and "verified" in status.note
    # ... while an explicit re-check of all active models reaches the probe, which reports the
    # missing endpoint instead of probing (no network in the tests).
    assert client.post("/v1/admin/models/probe", json={"all": True}, headers=headers).status_code == 202
    status = wait_for_finished()
    assert status.state == "finished"
    assert status.error and "LLAMA_CPP_BASE_URL" in status.error
    assert status.finished_at is not None
    # The status endpoint serves the same run; the admin listing carries it, too.
    again = client.get("/v1/admin/models/probe", headers=headers).json()
    assert again == status.model_dump(mode="json")
    assert client.get("/v1/admin/models", headers=headers).json()["probe"]["state"] == "finished"


def test_probe_status_404_before_any_run(overlay_path: Path) -> None:
    client = make_client(overlay_path.parent)
    assert client.get("/v1/admin/models/probe", headers=admin_headers(client)).status_code == 404


def test_probe_run_checks_only_the_visible_unverified_models(overlay_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch,
                                                             tmp_path: Path) -> None:
    # A second unverified visible model plus a hidden unverified one: the default run targets only
    # the visible unverified models; ``all`` re-probes every visible one.
    raw = json.loads(json.dumps(OVERLAY))
    raw["models"].append({"model": "qwen3.8-flash-next", "group": "qwen", "name": "Qwen3.8 Flash",
                          "unverified": True, "prompt_formats": ["chat"]})
    raw["models"].append({"model": "hidden-asr", "group": "hidden", "name": "Hidden ASR",
                          "visible": False, "unverified": True, "prompt_formats": ["chat"]})
    path = tmp_path / "models2.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setenv(capabilities.MODELS_PATH_ENV, str(path))

    seen: list[list[str] | None] = []
    gate = threading.Event()

    def fake_probe_and_update(**kwargs: Any) -> ProbeReport:
        seen.append(kwargs.get("only"))
        gate.set()
        return ProbeReport(written=False)

    monkeypatch.setattr(probe_runs, "probe_and_update", fake_probe_and_update)
    client = make_client(tmp_path)
    headers = admin_headers(client)

    assert client.post("/v1/admin/models/probe", json={}, headers=headers).status_code == 202
    assert gate.wait(5.0)
    wait_for_finished()
    # Verified and hidden models are left alone; only the visible unverified one is targeted.
    assert seen[-1] == ["qwen3.8-flash-next"]

    gate = threading.Event()
    assert client.post("/v1/admin/models/probe", json={"all": True}, headers=headers).status_code == 202
    assert gate.wait(5.0)
    wait_for_finished()
    # Every visible model (catalog order, embedding models included), the hidden one excluded.
    assert seen[-1] == ["qwen3.5-9b", "embeddinggemma-2", "qwen3.8-flash-next"]

    # An explicit model list is forced as given.
    gate = threading.Event()
    assert client.post("/v1/admin/models/probe", json={"models": ["glm-ocr"]},
                       headers=headers).status_code == 202
    assert gate.wait(5.0)
    wait_for_finished()
    assert seen[-1] == ["glm-ocr"]


def test_editing_a_model_is_refused_while_a_probe_runs(overlay_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    gate = threading.Event()
    released = threading.Event()

    def blocking_probe_and_update(**kwargs: Any) -> ProbeReport:
        gate.set()
        released.wait(5.0)
        return ProbeReport(written=False)

    monkeypatch.setattr(probe_runs, "probe_and_update", blocking_probe_and_update)
    client = make_client(overlay_path.parent)
    headers = admin_headers(client)
    # ``all`` guarantees a target list (the fixture's models are all verified), so the fake probe
    # actually runs and blocks until released.
    assert client.post("/v1/admin/models/probe", json={"all": True}, headers=headers).status_code == 202
    assert gate.wait(5.0)
    try:
        # A second run is refused ...
        assert client.post("/v1/admin/models/probe", json={}, headers=headers).status_code == 409
        # ... and so are model edits (the run rewrites the file from its own snapshot).
        response = client.patch("/v1/admin/models/qwen3.5-9b", json={"visible": False}, headers=headers)
        assert response.status_code == 409
    finally:
        released.set()
        wait_for_finished()
    # After the run the edits work again.
    assert client.patch("/v1/admin/models/qwen3.5-9b", json={"visible": False},
                        headers=headers).status_code == 200
