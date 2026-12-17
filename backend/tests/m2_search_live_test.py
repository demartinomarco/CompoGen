"""M2: live check against the owner's embedding endpoint (opt-in: ``COMPOGEN_LIVE_TESTS=1``).

Builds an in-memory index of the real datasets with the default remote embedding model and runs every mode.
Secrets are never printed.
"""
from __future__ import annotations

import os
import time

import pytest

from m2_search_support import DATA_ROOT
from uml_generator.domains.contracts.search import SearchRequest
from uml_generator.search.embedding import RemoteSearchEmbedder, default_embedding_model
from uml_generator.search.indexer import build_index, load_items
from uml_generator.search.memory_backend import InMemoryBackend
from uml_generator.search.service import SearchService
from uml_generator.search.structural import StructuralReranker, StructuralSettings


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1")
def test_live_search_with_remote_embeddings() -> None:
    from uml_generator.env import load_project_env

    load_project_env()
    if not os.environ.get("LLAMA_CPP_BASE_URL"):
        pytest.skip("LLAMA_CPP_BASE_URL is not set")

    embedder = RemoteSearchEmbedder.from_env(default_embedding_model())
    backend = InMemoryBackend()
    info = build_index(backend, embedder, items=load_items(DATA_ROOT)).info
    assert info.embedding_model == "embeddinggemma-2" and info.dims > 0
    service = SearchService(
        backend, embedder_factory=lambda _m: embedder,
        structural=StructuralReranker(StructuralSettings(workers=4, steps=500, candidates=10, timeout_s=60)),
    )

    def run(**kwargs):
        start = time.monotonic()
        page = service.search(SearchRequest(**kwargs))
        print(f"{kwargs['target']}/{kwargs['query_type']}/{page.mode.value}: {time.monotonic() - start:.2f} s, "
              f"top={[h.id for h in page.hits[:3]]}")
        return page

    spec = run(target="specifications", query_type="text", mode="semantic",
               query="communities of readers sharing physical books and discussing them")
    assert spec.hits[0].item_id == "se2_exams_20210205" and spec.hits[0].snippet

    detail = service.item("se2_exams_20210205")
    diagram = detail.diagrams[0].content
    cross = run(target="specifications", query_type="diagram", query=diagram)
    assert "se2_exams_20210205" in {h.item_id for h in cross.hits[:3]}

    shop = run(target="diagrams", query_type="text", query="online store with product recommendations and orders")
    assert "lissa_teastore" in {h.item_id for h in shop.hits[:3]}

    same = run(target="diagrams", query_type="diagram", query=diagram)
    assert same.hits[0].id == "se2_exams_20210205/v0_base" and same.hits[0].score > 0.95

    structural = run(target="diagrams", query_type="diagram", query=diagram, mode="structural",
                     exclude_item_ids=["se2_exams_20210205"])
    assert structural.total == 10 and not structural.warnings
    assert all(h.item_id != "se2_exams_20210205" for h in structural.hits)
    service.structural.close()
