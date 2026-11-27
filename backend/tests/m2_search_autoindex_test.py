"""M2: index check/build at search-service startup (background thread, lexical-only fallback, retries)."""
from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from m2_search_support import make_items
from uml_generator.search.autoindex import IndexBuilder
from uml_generator.search.embedding import HashingEmbedder
from uml_generator.search.indexer import build_index, plan_index
from uml_generator.search.memory_backend import InMemoryBackend
from uml_generator.search.service import SearchService
from uml_generator.search.structural import StructuralReranker, StructuralSettings
from uml_generator.services.search import app as search_app

MODEL = "hashing-256"


class FlakyEmbedder(HashingEmbedder):
    """Fails (connection refused to a private host) until ``healthy`` is set."""

    def __init__(self, state: dict) -> None:
        super().__init__(256)
        self.state = state

    def embed_documents(self, texts, *, normalize: bool = True):
        if not self.state["healthy"]:
            raise ConnectionError("HTTPConnectionPool(host='10.1.2.3', port=8080): connection refused")
        return super().embed_documents(texts, normalize=normalize)

    def embed_query(self, text):
        if not self.state["healthy"]:
            raise ConnectionError("HTTPConnectionPool(host='10.1.2.3', port=8080): connection refused")
        return super().embed_query(text)


def make(state: dict, backend: InMemoryBackend | None = None, gate: threading.Event | None = None, **kwargs):
    backend = backend or InMemoryBackend()

    def factory(model: str):
        if gate is not None:
            gate.wait(10)
        return FlakyEmbedder(state)

    builder = IndexBuilder(backend, factory, MODEL, items=make_items(extra=2), retry_seconds=0.05, **kwargs)
    service = SearchService(
        backend, embedder_factory=factory, indexer=builder,
        structural=StructuralReranker(StructuralSettings(workers=0, steps=30, timeout_s=60.0)),
    )
    return service, builder


@pytest.fixture
def client_for():
    def attach(service: SearchService) -> TestClient:
        search_app.app.dependency_overrides[search_app.get_search_service] = lambda: service
        return TestClient(search_app.app)

    yield attach
    search_app.app.dependency_overrides.clear()
    search_app.set_search_service(None)


def test_lexical_fallback_then_full_build_after_retry(client_for, caplog) -> None:
    state = {"healthy": False}
    service, builder = make(state)
    client = client_for(service)
    builder.start()
    assert builder.wait(10) == "lexical"
    info = service.backend.current()
    assert info.lexical_only and info.version.endswith("-lex") and info.dims == 0

    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "lexical-only"
    assert "next_retry_in_s" in health.json()["details"]
    assert client.post("/v1/search/specifications/from-text", json={"query": "books"}).status_code == 200
    assert client.get("/v1/items/beta_bookshop").status_code == 200
    for path, body in (("/v1/search/specifications/from-text", {"query": "books", "mode": "semantic"}),
                       ("/v1/search/diagrams/from-text", {"query": "books"})):
        response = client.post(path, json=body)
        assert response.status_code == 503 and "Embeddings unavailable" in response.json()["detail"]

    state["healthy"] = True
    assert builder.wait(10, until=("ready",)) == "ready"
    builder.stop()
    full = service.backend.current()
    assert not full.lexical_only and full.dims == 256 and full.version == info.version[: -len("-lex")]
    assert client.get("/health").json()["status"] == "ok"
    assert client.post("/v1/search/diagrams/from-text", json={"query": "books"}).status_code == 200
    assert "10.1.2.3" not in caplog.text and "10.1.2.3" not in health.text  # hosts are redacted


def test_indexing_state_returns_503_and_healthy(client_for) -> None:
    gate = threading.Event()
    service, builder = make({"healthy": True}, gate=gate)
    client = client_for(service)
    builder.start()
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "indexing"
    response = client.post("/v1/search/specifications/from-text", json={"query": "books"})
    assert response.status_code == 503 and "being built" in response.json()["detail"]
    gate.set()
    assert builder.wait(10) == "ready"
    assert client.post("/v1/search/specifications/from-text", json={"query": "books"}).status_code == 200


def test_up_to_date_index_is_kept_and_stale_index_rebuilt() -> None:
    backend = InMemoryBackend()
    first = build_index(backend, HashingEmbedder(), items=make_items(extra=2))
    service, builder = make({"healthy": True}, backend=backend)
    assert builder.run_once() and backend.current() == first.info  # no rebuild

    stale = InMemoryBackend()
    build_index(stale, HashingEmbedder(), items=make_items(extra=1))  # other data
    _, builder = make({"healthy": True}, backend=stale)
    assert plan_index(stale, MODEL, items=make_items(extra=2)).state == "stale"
    assert builder.run_once()
    assert stale.current().counts["specs"] == len(make_items(extra=2))
    assert stale.current().dataset_version.startswith("ds1-")


def test_startup_hook_starts_the_builder_and_auto_index_off(client_for, monkeypatch) -> None:
    state = {"healthy": True}
    service, builder = make(state)
    client_for(service)
    with TestClient(search_app.app):
        assert builder.wait(10) == "ready"

    monkeypatch.setenv("SEARCH_AUTO_INDEX", "0")
    monkeypatch.delenv("ELASTICSEARCH_URL", raising=False)
    monkeypatch.delenv("SEARCH_SNAPSHOT_PATH", raising=False)
    from uml_generator.search.service import service_from_env

    assert service_from_env().indexer is None


def test_snapshot_is_written_after_the_build(tmp_path) -> None:
    snapshot = tmp_path / "index.json"
    _, builder = make({"healthy": False}, snapshot=snapshot)
    assert not builder.run_once() and snapshot.is_file()
    restored = InMemoryBackend()
    restored.load_snapshot(snapshot)
    assert restored.current().lexical_only


def test_failed_build_is_ready_when_a_concurrent_build_activated_the_index() -> None:
    items = make_items(extra=2)
    winner = InMemoryBackend()
    build_index(winner, HashingEmbedder(256), items=items)

    class RacingBackend(InMemoryBackend):
        """``create_version`` loses the race: the other build's index becomes active, then it fails."""

        def create_version(self, info, specs, diagrams):
            self._versions, self._active = dict(winner._versions), winner._active
            raise RuntimeError("resource_already_exists_exception")

    backend = RacingBackend()
    builder = IndexBuilder(backend, lambda m: HashingEmbedder(256), MODEL, items=items, retry_seconds=0.05)
    assert builder.run_once() is True and builder.state == "ready" and builder.message is None
