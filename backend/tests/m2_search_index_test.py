"""M2: documents, titles, text helpers, in-memory backend and the versioned indexer."""
from __future__ import annotations

import pytest

from m2_search_support import DATA_ROOT, make_items
from uml_generator.search.backend import Filters, IndexNotReadyError
from uml_generator.search.documents import DocKind, build_documents, parse_diagram
from uml_generator.search.embedding import HashingEmbedder
from uml_generator.search.indexer import build_index, load_items
from uml_generator.search.memory_backend import InMemoryBackend
from uml_generator.search.text import highlight, split_identifier, tokenize
from uml_generator.search.titles import derive_title


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("We want to build an application, VirtualBookClub, that creates communities.", "VirtualBookClub"),
        ("Copilot is a driver-assistance system that helps car drivers.", "Copilot"),
        ("The application is a web-based online store designed to allow users to browse.", "Web-based online store"),
        ("Consider the following problem: in several courses, students look for peers.",
         "In several courses, students look for peers"),
        ("", "ds item"),
    ],
)
def test_derive_title(text: str, title: str) -> None:
    assert derive_title(text, "ds", "item") == title


def test_titles_of_the_real_datasets_are_short_and_named_where_possible() -> None:
    specs, _ = build_documents(load_items(DATA_ROOT))
    titles = {d["id"]: d["title"] for d in specs}
    assert titles["se2_exams_20210205"] == "VirtualBookClub"
    assert titles["se2_exams_20240719"] == "Copilot"
    assert titles["lissa_teastore"] == "Web-based online store"
    assert all(0 < len(t) <= 75 for t in titles.values())


def test_text_helpers() -> None:
    assert split_identifier("Getter_Setter_I") == "Getter Setter"
    assert split_identifier("WebClient") == "Web Client"
    assert tokenize("The Books are borrowed") == ["book", "borrow"]
    snippet = highlight("Members borrow books. Nothing else <here>. Books & loans.", "book")
    assert snippet == "Members borrow <mark>books</mark>. … <mark>Books</mark> &amp; loans."
    assert highlight("No match at all.", "zebra") is None


def test_documents_index_only_base_diagrams_with_dataset_source() -> None:
    specs, diagrams = build_documents(make_items())
    assert [d["id"] for d in specs] == ["alpha_library", "alpha_shop", "beta_bookshop", "beta_clinic"]
    assert sorted(d["id"] for d in diagrams) == [
        "alpha_library/v0_base", "alpha_library/v1_base", "alpha_shop/v0_base", "beta_bookshop/v0_base",
        "beta_clinic/v0_base",
    ]
    assert {d["tag"] for d in diagrams} == {"base"}
    assert {d["source"] for d in specs + diagrams} == {"dataset"}
    library = next(d for d in specs if d["id"] == "alpha_library")
    assert library["alternatives"] == ["v0_base", "v1_base"]
    shop = next(d for d in diagrams if d["id"] == "alpha_shop/v0_base")
    assert shop["components"] == ["Catalog Manager", "Database", "Payment Gateway", "Web Shop"]
    assert shop["interfaces"] == ["Catalog_I", "Payment_I", "Storage_I"]
    assert "Payment Gateway" in shop["text_repr"] and "Catalog;" in shop["text_repr"]
    assert len(shop["graph"]["adjacency"]) == len(shop["graph"]["node_names"]) == 7


def test_real_datasets_never_index_perturbations() -> None:
    _, diagrams = build_documents(load_items(DATA_ROOT))
    assert len(diagrams) == 30 and {d["tag"] for d in diagrams} == {"base"}
    assert {d["diagram_id"] for d in diagrams if d["item_id"] == "lissa_teammates"} == {"v0_base"}


def test_parse_diagram_raises_on_garbage() -> None:
    with pytest.raises(Exception):
        parse_diagram("not a diagram")


def test_indexer_is_idempotent_and_versioned() -> None:
    backend = InMemoryBackend()
    first = build_index(backend, HashingEmbedder(), items=make_items())
    assert first.created and first.info.version.startswith("s1-")
    assert first.info.counts == {"specs": 4, "diagrams": 5} and first.info.dims == 256
    again = build_index(backend, HashingEmbedder(), items=make_items())
    assert not again.created and again.info.version == first.info.version
    forced = build_index(backend, HashingEmbedder(), items=make_items(), force=True)
    assert forced.created and forced.info.version == first.info.version
    changed = build_index(backend, HashingEmbedder(), items=make_items(extra=1))
    assert changed.created and changed.info.version != first.info.version
    assert backend.current().version == changed.info.version and not backend.has_version(first.info.version)
    other_model = build_index(backend, HashingEmbedder(dims=64), items=make_items(extra=1))
    assert other_model.info.version != changed.info.version and other_model.info.embedding_model == "hashing-64"


def test_index_documents_carry_embeddings_windows_and_node_vectors() -> None:
    backend = InMemoryBackend()
    build_index(backend, HashingEmbedder(), items=make_items())
    spec = backend.find(DocKind.SPECS, Filters(item_ids=("alpha_library",)))[0]
    assert len(spec["embedding"]) == 256 and len(spec["windows"]) == 2
    diagram = backend.find(DocKind.DIAGRAMS, Filters(item_ids=("alpha_shop",)))[0]
    assert len(diagram["graph"]["node_embeddings"]) == len(diagram["graph"]["node_names"])


def test_memory_backend_bm25_filters_and_pages() -> None:
    backend = InMemoryBackend()
    with pytest.raises(IndexNotReadyError):
        backend.lexical(DocKind.SPECS, "x", Filters(), offset=0, size=10, highlight=False)
    build_index(backend, HashingEmbedder(), items=make_items(extra=15))

    result = backend.lexical(DocKind.SPECS, "books payment", Filters(), offset=0, size=10, highlight=True)
    assert result.hits[0].doc["id"] == "beta_bookshop" and result.total == 4  # clinic: "book appointments"
    assert "<mark>" in result.hits[0].highlight

    only_alpha = backend.lexical(DocKind.SPECS, "books", Filters(datasets=("alpha",)), offset=0, size=10,
                                 highlight=False)
    assert [h.doc["id"] for h in only_alpha.hits] == ["alpha_library"]
    excluded = backend.lexical(DocKind.SPECS, "books", Filters(exclude_item_ids=("beta_bookshop",)),
                               offset=0, size=10, highlight=False)
    assert "beta_bookshop" not in [h.doc["id"] for h in excluded.hits]

    vector = HashingEmbedder().embed_query("generic records")
    page1 = backend.vector(DocKind.SPECS, vector, Filters(), offset=0, size=10)
    page2 = backend.vector(DocKind.SPECS, vector, Filters(), offset=10, size=10)
    assert page1.total == page2.total == 19 and len(page1.hits) == 10 and len(page2.hits) == 9
    assert not {h.doc["id"] for h in page1.hits} & {h.doc["id"] for h in page2.hits}
    assert [h.score for h in page1.hits] == sorted((h.score for h in page1.hits), reverse=True)


def test_memory_snapshot_round_trip(tmp_path) -> None:
    backend = InMemoryBackend()
    info = build_index(backend, HashingEmbedder(), items=make_items()).info
    backend.save_snapshot(tmp_path / "index.json")
    loaded = InMemoryBackend.from_snapshot(tmp_path / "index.json")
    assert loaded.current() == info
    assert len(loaded.find(DocKind.DIAGRAMS, Filters())) == 5


def test_cli_builds_a_memory_snapshot_idempotently(tmp_path, capsys) -> None:
    import json

    from uml_generator.tools.build_search_index.__main__ import main

    snapshot = tmp_path / "idx.json"
    args = ["--backend", "memory", "--snapshot", str(snapshot), "--embedder", "hashing", "--data-root", str(DATA_ROOT)]
    assert main(args) == 0
    first = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert first["created"] and first["counts"] == {"specs": 17, "diagrams": 30}
    assert main(args) == 0
    second = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert not second["created"] and second["version"] == first["version"]


def test_es_backend_deep_page_and_server_errors() -> None:
    """Pages beyond max_result_window return the total only; ES 5xx maps to IndexNotReadyError (503)."""
    from types import SimpleNamespace

    from uml_generator.search.backend import Filters, IndexNotReadyError
    from uml_generator.search.documents import DocKind
    from uml_generator.search.es_backend import ElasticsearchBackend

    calls: list[dict] = []

    class FakeClient:
        fail = False

        def search(self, **kwargs):
            if self.fail:
                exc = type("ApiError", (Exception,), {})("boom")
                exc.meta = SimpleNamespace(status=503)
                raise exc
            calls.append(kwargs)
            return {"hits": {"total": {"value": 3}, "hits": []}}

    client = FakeClient()
    backend = ElasticsearchBackend(client)
    result = backend.lexical(DocKind.SPECS, "shop", Filters(), offset=20_000, size=10, highlight=True)
    assert result.total == 3 and result.hits == []
    assert calls[-1]["from_"] == 0 and calls[-1]["size"] == 0 and "highlight" not in calls[-1]
    client.fail = True
    with pytest.raises(IndexNotReadyError):
        backend.vector(DocKind.DIAGRAMS, [1.0, 0.0], Filters(), offset=0, size=10)
