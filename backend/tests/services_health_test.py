"""Service skeleton tests: health, capabilities, placeholders, OpenAPI export and light imports."""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from uml_generator.tools.export_openapi.__main__ import SERVICES, export_openapi

HEAVY_MODULES = ("llama_cpp", "sentence_transformers")


def client(service: str) -> TestClient:
    return TestClient(importlib.import_module(f"uml_generator.services.{service}.app").app)


@pytest.mark.parametrize("service", SERVICES)
def test_health(service: str) -> None:
    response = client(service).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == service


@pytest.mark.parametrize("service", SERVICES)
def test_service_import_does_not_load_heavy_modules(service: str) -> None:
    code = (
        "import importlib, json, sys\n"
        f"importlib.import_module('uml_generator.services.{service}.app')\n"
        f"print(json.dumps([m for m in {HEAVY_MODULES!r} + ('torch',) if m in sys.modules]))\n"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    loaded = json.loads(out.stdout.strip().splitlines()[-1])
    forbidden = HEAVY_MODULES if service == "evaluation" else HEAVY_MODULES + ("torch",)
    assert not [m for m in loaded if m in forbidden], loaded


def test_capabilities_endpoint() -> None:
    response = client("api").get("/v1/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["models"] and all("supports_thinking" in m for m in body["models"])
    assert any(rule["id"] == "gcd_not_with_cot" for rule in body["rules"])


def test_generate_rejects_constraint_violation_with_422() -> None:
    payload = {
        "specification": "x",
        "model": {"host": "openai", "model": "does-not-exist"},
    }
    for service in ("api", "generation"):
        response = client(service).post("/v1/generate", json=payload)
        assert response.status_code == 422
        assert response.json()["violations"][0]["rule"] == "model_known"


def test_placeholders_return_501() -> None:
    assert client("evaluation").post("/v1/evaluate", json={"candidate": "@startuml"}).status_code == 501
    assert client("evaluation").post("/v1/evaluate/syntax", json={"candidate": "@startuml"}).status_code == 501
    assert client("evaluation").get("/v1/metrics").json()["default_heuristics"][0] == "num_components"
    search = client("search")
    assert search.post("/v1/search/specifications/from-text", json={"query": "shop"}).status_code == 501
    assert search.post("/v1/search/diagrams/from-text",
                       json={"query": "shop", "mode": "structural"}).status_code == 422
    assert search.get("/v1/items/se2_exams_x").status_code == 501
    api = client("api")
    assert api.post("/v1/feedback", json={"target_type": "generation", "target_id": "g",
                                          "rating": "down"}).status_code == 401  # M5: login required
    assert api.get("/v1/generations", params={"sort": "title"}).status_code == 401  # M5: login required


def test_export_openapi(tmp_path) -> None:
    paths = export_openapi(tmp_path)
    assert sorted(p.name for p in paths) == sorted(f"{s}.openapi.json" for s in SERVICES)
    api = json.loads((tmp_path / "api.openapi.json").read_text())
    assert "/v1/capabilities" in api["paths"]
    assert "GenerationRequest" in api["components"]["schemas"]
