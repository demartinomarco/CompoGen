"""Example retrieval (lexical BM25, semantic with mocked embeddings, HTTP seam), selectors, leak filter."""
from __future__ import annotations

import random

import numpy as np
import pytest

from uml_generator.domains.models import TaskType
from uml_generator.prompts.few_shot import RetrievalFewShotSelector, StaticFewShotSelector
from uml_generator.prompts.leak_filter import (
    MIN_SHINGLES,
    NEAR_DUPLICATE_THRESHOLD,
    compute_exclusions,
    near_duplicates,
)
from uml_generator.prompts.retrieval import (
    ExampleRetriever,
    HttpExampleRetriever,
    InProcessExampleRetriever,
    RetrievedExample,
    dataset_corpus,
    get_example_retriever,
)
from uml_generator.prompts.text_index import BM25Index, tokenize
from uml_generator.inference.generation_executor import free_text_item
from uml_generator.storage.dataset_store import get_dataset_item, get_dataset_store

ITEM = "se2_exams_20200904"
UNRELATED = (
    "The city council wants a platform for reporting potholes and broken street lights. Citizens send "
    "photos and the position of the problem from a mobile app, municipal operators assign the reports to "
    "maintenance crews, and crews close them once fixed. The platform publishes monthly statistics."
)


def spec(item_id: str) -> str:
    return next(i for i in get_dataset_store().values() if i.make_item_id() == item_id).specification_text


# --- text index -----------------------------------------------------------------------------------


def test_tokenize_splits_plantuml_names_and_drops_stop_words() -> None:
    assert tokenize("The [Order Manager] --( Order_Data_I") == ["order", "manager", "order", "data"]


def test_bm25_ranks_the_matching_document_first() -> None:
    index = BM25Index(["auction bids items", "video lectures streaming", "auction house paintings"])
    scores = index.scores("auction bids")
    assert scores[0] > scores[2] > scores[1] == 0.0


# --- in-process retriever ---------------------------------------------------------------------------


def test_corpus_has_base_diagrams_only_one_per_item() -> None:
    corpus = dataset_corpus()
    assert len(corpus) == len({e.item_id for e in corpus}) == len(get_dataset_store())
    assert all(e.diagram_id.endswith("_base") for e in corpus)
    se2 = next(e for e in corpus if e.item_id == ITEM)
    assert se2.diagram_id == "v0_base"  # first of the two expert diagrams, deterministically


def test_lexical_retrieval_finds_the_item_itself_and_honours_exclusions() -> None:
    retriever = InProcessExampleRetriever()
    hits = retriever.retrieve(spec(ITEM), k=3, mode="lexical")
    assert isinstance(retriever, ExampleRetriever)
    assert hits[0].item_id == ITEM and len(hits) == 3
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)

    excluded = retriever.retrieve(spec(ITEM), k=3, mode="lexical", exclude_item_ids={ITEM})
    assert ITEM not in {h.item_id for h in excluded}
    lissa = retriever.retrieve(spec(ITEM), k=10, mode="lexical", datasets=["lissa"])
    assert {h.item_id.split("_")[0] for h in lissa} == {"lissa"} and len(lissa) == 4


def test_lexical_retrieval_on_diagrams() -> None:
    hits = InProcessExampleRetriever().retrieve("Auction Bid Manager", k=1, mode="lexical", target="diagram")
    assert hits and "Bid" in hits[0].diagram


class FakeEmbedder:
    """Hashing bag-of-words vectors; records the calls."""

    def __init__(self) -> None:
        self.encoded: list[int] = []
        self.queries: list[str] = []

    @staticmethod
    def _vector(text: str) -> np.ndarray:
        vector = np.zeros(256)
        for token in tokenize(text):
            vector[hash(token) % 256] += 1.0
        return vector

    def encode(self, texts):
        self.encoded.append(len(texts))
        return np.stack([self._vector(t) for t in texts])

    def embed_query(self, text):
        self.queries.append(text)
        return self._vector(text)


def test_semantic_retrieval_uses_embed_query_and_caches_the_corpus() -> None:
    embedder = FakeEmbedder()
    models = []
    retriever = InProcessExampleRetriever(
        embedding_model="fake-embed", embedder_factory=lambda m: models.append(m) or embedder
    )
    first = retriever.retrieve(spec(ITEM), k=2, mode="semantic")
    second = retriever.retrieve(spec(ITEM), k=2, mode="semantic", exclude_item_ids={ITEM})
    assert first[0].item_id == ITEM and pytest.approx(first[0].score) == 1.0
    assert ITEM not in {h.item_id for h in second}
    assert embedder.encoded == [len(dataset_corpus())]  # corpus embedded once
    assert embedder.queries == [spec(ITEM), spec(ITEM)] and models == ["fake-embed"]
    assert retriever.index_version.endswith(":fake-embed")


def test_semantic_retrieval_without_a_model_fails_clearly(monkeypatch) -> None:
    monkeypatch.setattr("uml_generator.prompts.retrieval.default_retrieval_embedding_model", lambda: None)
    with pytest.raises(RuntimeError, match="embedding model"):
        InProcessExampleRetriever().retrieve("x", k=1, mode="semantic")


# --- HTTP retriever (M2 seam) -------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self):
        self.posts, self.gets = [], []

    def post(self, url, json, timeout):
        self.posts.append((url, json))
        return FakeResponse({"index_version": "specs-v3", "hits": [
            {"id": ITEM, "item_id": ITEM, "dataset": "se2_exams", "score": 9.0},
            {"id": "lissa_ms", "item_id": "lissa_ms", "dataset": "lissa", "score": 5.0},
            {"id": "lissa_bbb", "item_id": "lissa_bbb", "dataset": "lissa", "score": 4.0},
        ]})

    def get(self, url, timeout):
        self.gets.append(url)
        item_id = url.rsplit("/", 1)[1]
        return FakeResponse({"item_id": item_id, "specification": f"spec {item_id}", "diagrams": [
            {"diagram_id": "v0_rename", "content": "renamed"},
            {"diagram_id": "v0_base", "content": f"diagram {item_id}"},
        ]})


def test_http_retriever_uses_the_search_contract_and_filters() -> None:
    session = FakeSession()
    retriever = HttpExampleRetriever(base_url="http://search:8000/", session=session)
    hits = retriever.retrieve("query", k=1, mode="semantic", exclude_item_ids={ITEM}, datasets=["lissa"])
    url, body = session.posts[0]
    assert url == "http://search:8000/v1/search/specifications/from-text"
    assert body["mode"] == "semantic" and body["exclude_item_ids"] == [ITEM] and body["datasets"] == ["lissa"]
    assert hits == [RetrievedExample("lissa_ms", "v0_base", 5.0, "spec lissa_ms", "diagram lissa_ms")]
    assert retriever.index_version == "specs-v3"
    assert session.gets == ["http://search:8000/v1/items/lissa_ms"]


def test_retriever_factory_follows_the_environment() -> None:
    assert isinstance(get_example_retriever({"SEARCH_SERVICE_URL": "http://search"}), HttpExampleRetriever)
    local = get_example_retriever({"RETRIEVAL_EMBEDDING_MODEL": "m"})
    assert isinstance(local, InProcessExampleRetriever) and local.embedding_model == "m"


# --- selectors ------------------------------------------------------------------------------------------


def test_static_selector_honours_exclusions_and_datasets() -> None:
    item = get_dataset_item("se2_exams/20200904")
    selector = StaticFewShotSelector()
    icsa = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=3, seed=21)
    same = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=3, seed=21, exclude_item_ids={ITEM})
    assert icsa == same  # excluding only the item itself is the ICSA sampling
    banned = {icsa[0].item_id}
    other = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=3, seed=21, exclude_item_ids=banned)
    assert not banned & {e.item_id for e in other}
    lissa = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=3, seed=21, datasets=["lissa"])
    assert {e.item_id.split("_")[0] for e in lissa} == {"lissa"}


def test_static_selector_for_free_text_draws_from_all_datasets() -> None:
    examples = StaticFewShotSelector().select(
        task_type=TaskType.GENERATION, dataset_item=free_text_item("x"), k=3, seed=1, exclude_item_ids={ITEM}
    )
    assert len(examples) == 3 and ITEM not in {e.item_id for e in examples}


def test_retrieval_selector_excludes_the_item_and_extra_ids() -> None:
    item = get_dataset_item("se2_exams/20200904")
    selector = RetrievalFewShotSelector(InProcessExampleRetriever(), "lexical")
    first = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=2, seed=0)
    assert ITEM not in {e.item_id for e in first} and len(first) == 2
    banned = {first[0].item_id}
    second = selector.select(task_type=TaskType.GENERATION, dataset_item=item, k=2, seed=0, exclude_item_ids=banned)
    assert not banned & {e.item_id for e in second}
    assert all(e.selector == "lexical" and e.score is not None for e in second)


# --- leak filter ----------------------------------------------------------------------------------------


def _edit(text: str, rate: float = 0.1, seed: int = 0) -> str:
    rng = random.Random(seed)
    return " ".join("changed" if rng.random() < rate else word for word in text.split())


@pytest.mark.parametrize("item_id", [i.make_item_id() for i in get_dataset_store().values()])
def test_a_pasted_dataset_spec_matches_only_its_item(item_id: str) -> None:
    assert list(near_duplicates(spec(item_id))) == [item_id]
    assert near_duplicates(spec(item_id))[item_id] == 1.0


@pytest.mark.parametrize("item_id", [ITEM, "lissa_teammates", "se2_exams_20240719"])
def test_lightly_edited_or_partial_specs_are_caught(item_id: str) -> None:
    text = spec(item_id)
    assert list(near_duplicates(_edit(text))) == [item_id]
    half = " ".join(text.split()[: len(text.split()) // 2])
    assert list(near_duplicates(half)) == [item_id]


def test_unrelated_and_short_specs_are_not_flagged() -> None:
    assert near_duplicates(UNRELATED) == {}
    assert near_duplicates("Design a web shop with payments.") == {}
    # a short excerpt below MIN_SHINGLES is never flagged, even if verbatim
    words = spec(ITEM).split()[: MIN_SHINGLES]
    assert near_duplicates(" ".join(words)) == {}
    assert 0 < NEAR_DUPLICATE_THRESHOLD < 0.65


def test_compute_exclusions_merges_source_near_duplicates_and_extra() -> None:
    result = compute_exclusions(_edit(spec("lissa_ms")), source_item_id=ITEM, extra=["lissa_bbb", ITEM])
    assert result.item_ids == (ITEM, "lissa_ms", "lissa_bbb")
    assert set(result.near_duplicates) == {"lissa_ms"}
    assert compute_exclusions(UNRELATED).item_ids == ()
