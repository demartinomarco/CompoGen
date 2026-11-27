"""M2: Elasticsearch integration (opt-in).

Runs only with ``COMPOGEN_ES_TESTS=1`` and ``ELASTICSEARCH_URL`` pointing to a disposable single-node
Elasticsearch 8 (security disabled), e.g.::

    docker run -d --name compogen-m2-es -p 19200:9200 -e discovery.type=single-node \\
        -e xpack.security.enabled=false -e ES_JAVA_OPTS="-Xms512m -Xmx512m" elasticsearch:8.19.3
    COMPOGEN_ES_TESTS=1 ELASTICSEARCH_URL=http://localhost:19200 pytest tests/m2_search_es_test.py

The test uses a random index prefix and deletes its indices afterwards.
"""
from __future__ import annotations

import os
import uuid

import pytest

from m2_search_support import LIBRARY, SHOP, make_items
from uml_generator.domains.contracts.search import SearchRequest
from uml_generator.search.backend import Filters
from uml_generator.search.documents import DocKind
from uml_generator.search.embedding import HashingEmbedder
from uml_generator.search.indexer import build_index
from uml_generator.search.service import SearchService
from uml_generator.search.structural import StructuralReranker, StructuralSettings

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPOGEN_ES_TESTS") != "1" or not os.environ.get("ELASTICSEARCH_URL"),
    reason="set COMPOGEN_ES_TESTS=1 and ELASTICSEARCH_URL",
)


@pytest.fixture
def es_backend():
    from uml_generator.search.es_backend import ElasticsearchBackend

    backend = ElasticsearchBackend.from_url(os.environ["ELASTICSEARCH_URL"], prefix=f"compogen-test-{uuid.uuid4().hex[:8]}")
    yield backend
    for index in dict(backend.client.indices.get(index=f"{backend.prefix}-*", ignore_unavailable=True)):
        backend.client.indices.delete(index=index)
    backend.client.close()


def test_elasticsearch_backend_end_to_end(es_backend) -> None:
    assert es_backend.current() is None
    first = build_index(es_backend, HashingEmbedder(), items=make_items(extra=12))
    assert first.created and es_backend.current() == first.info
    assert not build_index(es_backend, HashingEmbedder(), items=make_items(extra=12)).created

    # a new version swaps the aliases and drops the old indices
    second = build_index(es_backend, HashingEmbedder(), items=make_items(extra=13))
    assert es_backend.current().version == second.info.version
    assert not es_backend.has_version(first.info.version) and es_backend.has_version(second.info.version)

    lexical = es_backend.lexical(DocKind.SPECS, "books payment", Filters(), offset=0, size=10, highlight=True)
    assert lexical.hits[0].doc["id"] == "beta_bookshop"
    assert "<mark>" in lexical.hits[0].highlight

    filtered = es_backend.lexical(DocKind.SPECS, "books", Filters(datasets=("alpha",)), offset=0, size=10,
                                  highlight=False)
    assert [h.doc["id"] for h in filtered.hits] == ["alpha_library"]

    vector = HashingEmbedder().embed_query("generic records")
    page1 = es_backend.vector(DocKind.SPECS, vector, Filters(), offset=0, size=10)
    page2 = es_backend.vector(DocKind.SPECS, vector, Filters(), offset=10, size=10)
    assert page1.total == page2.total == 17 and len(page1.hits) == 10 and len(page2.hits) == 7
    assert -1.0 <= page1.hits[-1].score <= page1.hits[0].score <= 1.0001

    diagrams = es_backend.find(DocKind.DIAGRAMS, Filters())
    assert len(diagrams) == 18 and {d["tag"] for d in diagrams} == {"base"}

    service = SearchService(
        es_backend,
        embedder_factory=lambda _m: HashingEmbedder(),
        structural=StructuralReranker(StructuralSettings(workers=0, steps=30)),
    )
    semantic = service.search(SearchRequest(target="diagrams", query_type="diagram", query=SHOP,
                                            exclude_item_ids=["beta_bookshop"]))
    assert semantic.hits[0].id == "alpha_shop/v0_base" and semantic.index_version == second.info.version
    assert "beta_bookshop" not in {h.item_id for h in semantic.hits}
    structural = service.search(SearchRequest(target="diagrams", query_type="diagram", query=LIBRARY,
                                              mode="structural", page_size=5))
    assert structural.total == 10 and len(structural.hits) == 5 and not structural.warnings
    detail = service.item("alpha_library")
    assert [d.diagram_id for d in detail.diagrams] == ["v0_base", "v1_base"]
