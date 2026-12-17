"""M2: search service endpoints (TestClient over the in-memory backend and the hashing embedder)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from m2_search_support import CLINIC, LIBRARY, SHOP, make_items, make_service
from uml_generator.search.client import HttpExampleRetriever, RetrievedExample
from uml_generator.search.memory_backend import InMemoryBackend
from uml_generator.search.service import SearchService
from uml_generator.services.search import app as search_app


@pytest.fixture
def service() -> SearchService:
    return make_service(make_items(extra=12))


@pytest.fixture
def client(service: SearchService):
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: service
    yield TestClient(search_app.app)
    search_app.app.dependency_overrides.clear()


def ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [h["id"] for h in response.json()["hits"]]


def test_specifications_from_text_lexical_default(client: TestClient, service: SearchService) -> None:
    response = client.post("/v1/search/specifications/from-text", json={"query": "payment gateway books"})
    body = response.json()
    assert body["mode"] == "lexical" and body["index_version"] == service.backend.current().version
    assert body["embedding_model"] == "hashing-256" and body["warnings"] == []
    top = body["hits"][0]
    assert top["id"] == "beta_bookshop" and top["kind"] == "specification" and top["diagram_id"] is None
    assert "<mark>" in top["snippet"] and top["source"] == "dataset" and top["alternatives"] == ["v0_base"]
    assert top["title"] == "A bookshop sells books online"


def test_specifications_from_text_semantic(client: TestClient) -> None:
    response = client.post("/v1/search/specifications/from-text",
                           json={"query": "patients book appointments notifications", "mode": "semantic"})
    body = response.json()
    assert body["mode"] == "semantic" and body["hits"][0]["id"] == "beta_clinic"
    assert body["total"] == 16  # every specification gets a cosine score
    # best-matching sentence window, no marks
    assert "appointments" in body["hits"][0]["snippet"] and "<mark>" not in body["hits"][0]["snippet"]


def test_specifications_from_diagram_cross_modal(client: TestClient) -> None:
    response = client.post("/v1/search/specifications/from-diagram", json={"query": CLINIC})
    assert response.json()["mode"] == "semantic"
    assert ids(response)[0] == "beta_clinic"


def test_diagrams_from_diagram_semantic_default_with_name_snippets(client: TestClient) -> None:
    response = client.post("/v1/search/diagrams/from-diagram", json={"query": SHOP})
    body = response.json()
    assert body["mode"] == "semantic" and body["hits"][0]["id"] == "alpha_shop/v0_base"
    hit = body["hits"][0]
    assert hit["kind"] == "diagram" and hit["diagram_id"] == "v0_base" and hit["item_id"] == "alpha_shop"
    assert "<mark>Web Shop</mark>" in hit["snippet"] and "Interfaces: <mark>Catalog_I</mark>" in hit["snippet"]
    assert hit["title"] == "ShopMaster (v0_base)"


def test_diagrams_from_text_semantic(client: TestClient) -> None:
    response = client.post("/v1/search/diagrams/from-text", json={"query": "loan manager library app"})
    hits = response.json()["hits"]
    assert hits[0]["item_id"] == "alpha_library" and "<mark>Loan Manager</mark>" in hits[0]["snippet"]


def test_only_base_diagrams_are_returned(client: TestClient) -> None:
    response = client.post("/v1/search/diagrams/from-diagram", json={"query": SHOP, "page_size": 50})
    found = ids(response)
    assert len(found) == response.json()["total"] == 17
    assert all(i.endswith("_base") for i in found)
    assert "alpha_library/v1_base" in found


def test_dataset_filter_and_exclusion(client: TestClient) -> None:
    only_beta = client.post("/v1/search/diagrams/from-diagram", json={"query": SHOP, "datasets": ["beta"]})
    assert {h["dataset"] for h in only_beta.json()["hits"]} == {"beta"} and only_beta.json()["total"] == 2
    excluded = client.post("/v1/search/diagrams/from-diagram",
                           json={"query": SHOP, "exclude_item_ids": ["alpha_shop", "beta_bookshop"]})
    assert not {"alpha_shop", "beta_bookshop"} & {h["item_id"] for h in excluded.json()["hits"]}
    lexical = client.post("/v1/search/specifications/from-text",
                          json={"query": "books", "exclude_item_ids": ["beta_bookshop"], "datasets": ["alpha", "beta"]})
    assert "beta_bookshop" not in ids(lexical)


def test_pages_of_ten(client: TestClient) -> None:
    first = client.post("/v1/search/specifications/from-text", json={"query": "records", "mode": "semantic"}).json()
    second = client.post("/v1/search/specifications/from-text",
                         json={"query": "records", "mode": "semantic", "page": 2}).json()
    assert first["page_size"] == 10 and len(first["hits"]) == 10 and len(second["hits"]) == 6
    assert first["total"] == second["total"] == 16
    assert not {h["id"] for h in first["hits"]} & {h["id"] for h in second["hits"]}
    beyond = client.post("/v1/search/specifications/from-text", json={"query": "records", "mode": "semantic", "page": 3})
    assert beyond.json()["hits"] == []


def test_without_snippets(client: TestClient) -> None:
    for path, query in (("specifications/from-text", "books"), ("diagrams/from-diagram", SHOP)):
        response = client.post(f"/v1/search/{path}", json={"query": query, "with_snippets": False})
        assert all(h["snippet"] is None for h in response.json()["hits"])


def test_structural_rerank_scores_and_alignment(client: TestClient) -> None:
    response = client.post("/v1/search/diagrams/from-diagram",
                           json={"query": LIBRARY, "mode": "structural", "exclude_item_ids": ["alpha_library"]})
    body = response.json()
    assert response.status_code == 200 and body["mode"] == "structural" and body["warnings"] == []
    assert body["total"] == 10  # the candidate set
    scores = [h["score"] for h in body["hits"]]
    assert scores == sorted(scores, reverse=True) and all(0.0 <= s <= 1.0 for s in scores)
    assert any("<mark>" in h["snippet"] for h in body["hits"])


def test_structural_cache_and_time_budget(service: SearchService) -> None:
    from uml_generator.domains.contracts.search import SearchRequest

    request = SearchRequest(target="diagrams", query_type="diagram", query=SHOP, mode="structural")
    first = service.search(request)
    assert len(service.structural._cache) == 10
    assert service.search(request).hits == first.hits  # served from the cache

    rushed = make_service(make_items(extra=12), timeout_s=0.0)
    page = rushed.search(request)
    assert page.warnings and all(h.score == 0.0 for h in page.hits)
    assert len(page.hits) == 10  # unscored candidates keep their semantic order


def test_structural_needs_a_parsable_diagram(client: TestClient) -> None:
    response = client.post("/v1/search/diagrams/from-diagram", json={"query": "just words", "mode": "structural"})
    assert response.status_code == 422
    # semantic mode accepts any text as a diagram query
    assert client.post("/v1/search/diagrams/from-diagram", json={"query": "just words"}).status_code == 200


def test_invalid_modes_are_rejected(client: TestClient) -> None:
    assert client.post("/v1/search/diagrams/from-text", json={"query": "q", "mode": "structural"}).status_code == 422
    assert client.post("/v1/search/specifications/from-diagram",
                       json={"query": "q", "mode": "lexical"}).status_code == 422
    assert client.post("/v1/search", json={"target": "diagrams", "query_type": "text", "query": "q",
                                           "mode": "lexical"}).status_code == 422


def test_generic_search(client: TestClient) -> None:
    response = client.post("/v1/search", json={"target": "specifications", "query_type": "text", "query": "books"})
    body = response.json()
    assert body["target"] == "specifications" and body["mode"] == "lexical"
    assert body["hits"][0]["id"] in {"beta_bookshop", "alpha_library"}


def test_item_detail(client: TestClient) -> None:
    response = client.get("/v1/items/alpha_library")
    body = response.json()
    assert body["title"] == "Web-based library platform" and body["dataset"] == "alpha"
    assert body["specification"].startswith("The application is")
    assert [d["diagram_id"] for d in body["diagrams"]] == ["v0_base", "v1_base"]
    assert body["diagrams"][0]["content"] == LIBRARY
    assert client.get("/v1/items/alpha_nope").status_code == 404


def test_503_when_the_index_is_missing() -> None:
    empty = SearchService(InMemoryBackend())
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: empty
    try:
        client = TestClient(search_app.app)
        assert client.post("/v1/search/specifications/from-text", json={"query": "x"}).status_code == 503
        assert client.get("/v1/items/alpha_shop").status_code == 503
    finally:
        search_app.app.dependency_overrides.clear()


def test_503_when_embeddings_fail() -> None:
    service = make_service()

    class Broken:
        model_name = "hashing-256"

        def embed_query(self, text):
            raise ConnectionError("endpoint down")

        def embed_documents(self, texts, *, normalize=True):
            raise ConnectionError("endpoint down")

    service._embedders = {"hashing-256": Broken()}
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: service
    try:
        client = TestClient(search_app.app)
        response = client.post("/v1/search/diagrams/from-text", json={"query": "x"})
        assert response.status_code == 503 and "ConnectionError" in response.json()["detail"]
        assert client.post("/v1/search/specifications/from-text", json={"query": "books"}).status_code == 200
    finally:
        search_app.app.dependency_overrides.clear()


def test_default_service_without_endpoint_builds_a_lexical_index_at_startup(monkeypatch) -> None:
    monkeypatch.delenv("ELASTICSEARCH_URL", raising=False)
    monkeypatch.delenv("SEARCH_SNAPSHOT_PATH", raising=False)
    monkeypatch.delenv("LLAMA_CPP_BASE_URL", raising=False)
    monkeypatch.delenv("SEARCH_AUTO_INDEX", raising=False)
    monkeypatch.setenv("SEARCH_INDEX_RETRY_SECONDS", "3600")
    search_app.set_search_service(None)
    try:
        with TestClient(search_app.app) as client:  # runs the startup hook
            service = search_app.get_search_service()
            assert service.indexer.wait(30) == "lexical"
            health = client.get("/health").json()
            assert health["status"] == "lexical-only" and health["details"]["lexical_only"] is True
            assert "LLAMA_CPP_BASE_URL" in health["details"]["message"]
            assert client.post("/v1/search/specifications/from-text", json={"query": "shop"}).status_code == 200
            semantic = client.post("/v1/search/specifications/from-text", json={"query": "shop", "mode": "semantic"})
            assert semantic.status_code == 503 and "Embeddings unavailable" in semantic.json()["detail"]
    finally:
        search_app.set_search_service(None)


def test_http_example_retriever(client: TestClient) -> None:
    retriever = HttpExampleRetriever("http://testserver", session=client)
    examples = retriever.retrieve("books payment gateway", k=2, mode="lexical", datasets=None,
                                  exclude_item_ids=["beta_bookshop"])
    assert len(examples) == 2 and all(isinstance(e, RetrievedExample) for e in examples)
    assert "beta_bookshop" not in {e.item_id for e in examples}
    first = examples[0]
    assert first.diagram_id == "v0_base" and first.diagram.startswith("@startuml") and first.specification
    assert retriever.last_index_version and retriever.last_index_version.startswith("s1-")

    semantic = retriever.retrieve("generic records", k=12, mode="semantic", datasets=["gamma"], exclude_item_ids=[])
    assert len(semantic) == 12 and {e.item_id.split("_")[0] for e in semantic} == {"gamma"}
    assert len({e.item_id for e in semantic}) == 12  # one example per item, across pages

    diagrams = HttpExampleRetriever("http://testserver", session=client, target="diagrams")
    best = diagrams.retrieve("loan manager library", k=3, mode="semantic", datasets=None, exclude_item_ids=[])
    assert best[0].item_id == "alpha_library" and len({e.item_id for e in best}) == 3
    # diagrams-from-text is semantic only: the client forces the mode (M1 contract handling)
    assert diagrams.retrieve("loan manager library", k=1, mode="lexical")[0].item_id == "alpha_library"
    via_kwarg = retriever.retrieve("loan manager library", k=1, mode="semantic", target="diagram")
    assert via_kwarg[0].item_id == "alpha_library"
    assert retriever.retrieve("x", k=0, mode="lexical", datasets=None, exclude_item_ids=[]) == []


def test_single_client_against_the_search_app(client: TestClient, monkeypatch) -> None:
    """The one HTTP client (prompts.retrieval) against the real search app, as the generation service uses it."""
    from uml_generator.prompts import retrieval
    from uml_generator.search import client as client_alias

    assert client_alias.HttpExampleRetriever is retrieval.HttpExampleRetriever
    assert client_alias.RetrievedExample is retrieval.RetrievedExample
    retriever = retrieval.get_example_retriever({"SEARCH_SERVICE_URL": "http://testserver"})
    assert isinstance(retriever, retrieval.HttpExampleRetriever) and isinstance(retriever, retrieval.ExampleRetriever)
    retriever.session = client
    examples = retriever.retrieve("books payment gateway", k=2, mode="lexical",
                                  exclude_item_ids=frozenset({"beta_bookshop"}))
    assert len(examples) == 2 and "beta_bookshop" not in {e.item_id for e in examples}
    assert examples[0].diagram.startswith("@startuml") and examples[0].diagram_id.endswith("_base")
    assert retrieval.retriever_index_version(retriever) == retriever.last_index_version
    diagram = retriever.retrieve("loan manager library", k=1, mode="lexical", target="diagram")
    assert diagram[0].item_id == "alpha_library" and diagram[0].diagram_id.endswith("_base")

    calls = []
    original_get = client.get
    monkeypatch.setattr(client, "get", lambda url, **kw: calls.append(url) or original_get(url, **kw))
    retriever.retrieve("loan manager library", k=1, mode="lexical", target="diagram")
    assert calls == []  # item details cached per index version

    # error path: no index -> 503, reported without the URL
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: SearchService(InMemoryBackend())
    with pytest.raises(retrieval.SearchServiceError, match="HTTP 503"):
        retrieval.HttpExampleRetriever("http://testserver", session=client).retrieve("x", k=1, mode="lexical")
