"""M6: search filters the UI exposes (datasets: all / subset / none; excluded items) in every search mode, the
gateway's forwarding of those filters, and the leak filter end to end (generation RAG → search service)."""
from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from m2_search_support import SHOP, make_items, make_service
from m5_support import SEARCH, Downstream, make_client
from uml_generator.domains.contracts.search import SEARCH_MODES, search_path
from uml_generator.search.service import SearchService
from uml_generator.services.search import app as search_app

ALL_DATASETS = ["alpha", "beta", "gamma"]
QUERIES = {"text": "books payment gateway catalog records", "diagram": SHOP}
COMBINATIONS = [
    (target.value, query_type.value, mode.value)
    for (target, query_type), modes in SEARCH_MODES.items()
    for mode in modes
]
IDS = [f"{t}-from-{q}-{m}" for t, q, m in COMBINATIONS]


@pytest.fixture(scope="module")
def service() -> SearchService:
    return make_service(make_items(extra=4))


@pytest.fixture
def client(service: SearchService):
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: service
    yield TestClient(search_app.app)
    search_app.app.dependency_overrides.clear()


def search(client: TestClient, target: str, query_type: str, mode: str, **filters: Any) -> dict[str, Any]:
    response = client.post(f"/v1/search/{target}/from-{query_type}",
                           json={"query": QUERIES[query_type], "mode": mode, "page_size": 50, **filters})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == mode
    return body


def hit_ids(body: dict[str, Any]) -> list[str]:
    return [h["id"] for h in body["hits"]]


@pytest.mark.parametrize(("target", "query_type", "mode"), COMBINATIONS, ids=IDS)
def test_every_dataset_listed_equals_no_dataset_filter(client, target, query_type, mode) -> None:
    unfiltered = search(client, target, query_type, mode)
    listed = search(client, target, query_type, mode, datasets=ALL_DATASETS)
    assert unfiltered["hits"] and hit_ids(listed) == hit_ids(unfiltered)
    assert listed["total"] == unfiltered["total"]
    assert {h["dataset"] for h in unfiltered["hits"]} <= set(ALL_DATASETS)


@pytest.mark.parametrize(("target", "query_type", "mode"), COMBINATIONS, ids=IDS)
def test_dataset_subset_keeps_only_those_datasets(client, target, query_type, mode) -> None:
    unfiltered = search(client, target, query_type, mode)
    subset = search(client, target, query_type, mode, datasets=["beta"])
    assert subset["hits"] and {h["dataset"] for h in subset["hits"]} == {"beta"}
    assert subset["total"] <= unfiltered["total"]
    if mode != "structural":  # same ranking, restricted to the subset
        assert hit_ids(subset) == [h["id"] for h in unfiltered["hits"] if h["dataset"] == "beta"]


@pytest.mark.parametrize(("target", "query_type", "mode"), COMBINATIONS, ids=IDS)
@pytest.mark.parametrize("datasets", [[], ["no-such-dataset"]], ids=["none", "unknown"])
def test_no_selected_dataset_returns_no_hits(client, target, query_type, mode, datasets) -> None:
    body = search(client, target, query_type, mode, datasets=datasets)
    assert body["hits"] == [] and body["total"] == 0


@pytest.mark.parametrize(("target", "query_type", "mode"), COMBINATIONS, ids=IDS)
def test_excluded_items_never_appear(client, target, query_type, mode) -> None:
    unfiltered = search(client, target, query_type, mode)
    excluded = ["alpha_shop", "beta_bookshop", "alpha_library"]
    body = search(client, target, query_type, mode, exclude_item_ids=excluded)
    assert body["hits"] and not set(excluded) & {h["item_id"] for h in body["hits"]}
    removed = sum(h["item_id"] in excluded for h in unfiltered["hits"])
    if mode != "structural":  # structural reports the size of its candidate set
        assert body["total"] == unfiltered["total"] - removed


@pytest.mark.parametrize(("target", "query_type", "mode"), COMBINATIONS, ids=IDS)
def test_dataset_and_exclusion_filters_combine(client, target, query_type, mode) -> None:
    body = search(client, target, query_type, mode, datasets=["beta"], exclude_item_ids=["beta_bookshop"])
    assert {h["item_id"] for h in body["hits"]} == {"beta_clinic"}


def test_item_detail_ignores_search_filters(client) -> None:
    # The leak filter applies to search results, not to opening an item explicitly.
    assert client.get("/v1/items/beta_bookshop").status_code == 200


# --- gateway forwarding ---------------------------------------------------------------------------------


@pytest.fixture
def gateway(tmp_path):
    downstream = Downstream()
    page = {"target": "diagrams", "query_type": "diagram", "mode": "semantic", "page": 1, "page_size": 10,
            "total": 0, "hits": [], "warnings": [], "index_version": "v", "embedding_model": "m"}
    for target, query_type in SEARCH_MODES:
        downstream.on("POST", f"{SEARCH}{search_path(target, query_type)}",
                      {**page, "target": target.value, "query_type": query_type.value})
    with make_client(tmp_path, downstream) as c:
        yield c, downstream


@pytest.mark.parametrize(("datasets", "forwarded"), [(None, "absent"), ([], []), (["lissa"], ["lissa"])])
def test_gateway_forwards_the_dataset_filter_unchanged(gateway, datasets, forwarded) -> None:
    client, downstream = gateway
    body: dict[str, Any] = {"query": "q", "exclude_item_ids": ["se2_exams_20200904"]}
    if datasets is not None:
        body["datasets"] = datasets
    assert client.post("/v1/search/specifications/from-text", json=body).status_code == 200
    sent = downstream.body()
    # "no dataset selected" ([]) must not turn into "every dataset" (absent / None)
    assert sent.get("datasets", "absent") == forwarded
    assert sent["exclude_item_ids"] == ["se2_exams_20200904"]


# --- leak filter end to end: generation RAG through the search service ---------------------------------


class RecordingSession:
    """Wraps the search app's TestClient and records the JSON bodies the retriever sends."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.bodies: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any):
        self.bodies.append(json.loads(json.dumps(kwargs.get("json"))))
        return self.client.post(url, **kwargs)

    def get(self, url: str, **kwargs: Any):
        return self.client.get(url, **kwargs)


@pytest.fixture(scope="module")
def dataset_service() -> SearchService:
    from uml_generator.storage.dataset_store import get_dataset_store

    return make_service(list(get_dataset_store().values()))


@pytest.fixture
def dataset_search_client(dataset_service: SearchService):
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: dataset_service
    yield TestClient(search_app.app)
    search_app.app.dependency_overrides.clear()


@pytest.mark.parametrize("pasted", [False, True], ids=["source_item_id", "pasted_spec"])
def test_rag_through_the_search_service_never_returns_the_source_item(dataset_search_client, pasted) -> None:
    from m6_generation_stream_test import ITEM_A, ScriptedClient, make_engine, record_of, request, run
    from uml_generator.prompts.retrieval import HttpExampleRetriever

    session = RecordingSession(dataset_search_client)
    retriever = HttpExampleRetriever("http://testserver", session=session)
    engine = make_engine(ScriptedClient())
    for executor in (engine.service.chat_executor, engine.service.text_executor):
        executor.retriever = retriever

    req = request(ITEM_A, rag={"enabled": True, "k": 3, "mode": "semantic"})
    if pasted:  # free text without source_item_id: caught by the near-duplicate filter
        req = request(None, specification=req.specification + "\nEvery access is logged.",
                      rag={"enabled": True, "k": 3, "mode": "semantic"})
    record = record_of(run(engine, req))

    assert len(record.examples) == 3 and all(e.role == "rag" for e in record.examples)
    assert ITEM_A in record.excluded_item_ids
    assert not set(record.excluded_item_ids) & {e.item_id for e in record.examples}
    assert session.bodies and all(ITEM_A in b["exclude_item_ids"] for b in session.bodies)
    assert record.index_version and record.index_version.startswith("s1-")


def test_without_the_leak_filter_the_source_item_would_be_the_top_hit(dataset_search_client) -> None:
    """Guards the test above: the source item really is what an unfiltered search finds first."""
    from m6_generation_stream_test import ITEM_A, spec

    body = dataset_search_client.post("/v1/search/specifications/from-text",
                                      json={"query": spec(ITEM_A), "mode": "semantic"}).json()
    assert body["hits"][0]["item_id"] == ITEM_A

