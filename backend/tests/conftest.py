"""Test-wide isolation from the owner's environment.

The real `.env` is never loaded and the model catalog never calls the llama.cpp endpoint, unless a test
opts in (the live tests, gated by `COMPOGEN_LIVE_TESTS=1`).
"""
from __future__ import annotations

import pytest

from uml_generator.domains import capabilities


@pytest.fixture(autouse=True)
def _isolate_model_catalog(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, tmp_path_factory):
    if request.node.get_closest_marker("live"):
        yield
        return
    monkeypatch.setenv("COMPOGEN_ENV_FILE", str(tmp_path_factory.getbasetemp() / "no.env"))
    monkeypatch.setenv(capabilities.MODEL_DISCOVERY_ENV, "0")
    monkeypatch.delenv("COMPOGEN_CALIBRATION_DIR", raising=False)  # no automatic recalibration in tests
    capabilities.set_catalog_provider(None)
    yield
    capabilities.set_catalog_provider(None)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "live: test against the owner's endpoint (COMPOGEN_LIVE_TESTS=1)")
