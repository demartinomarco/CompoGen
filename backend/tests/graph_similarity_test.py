"""Tests of the structural graph similarity (GraphSimilarity, GraphSimilarityMask).

The original tests called `GraphSimilarity(graph_a, graph_b).compute_similarity()`, an API that
no longer exists: the class now takes no graphs and `compute_similarity_pair(first, second,
mask_soft)` returns the harmonic mean of the matched-node fractions in both directions (1.0 for
identical graphs). The node-matching mask comes from `GraphSimilarityMask` and an embedder.

The ICSA matching runs 5000 optimisation steps (~20 s per pair on CPU), so the tests lower
`steps`; the scores asserted here are properties that hold at any step count.
"""
from __future__ import annotations

import numpy as np
import pytest
import torch

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.graph_similarity import GraphSimilarity, GraphSimilarityMask
from uml_generator.evalutation.graph_similarity_pair import compute_graph_similarity_pair
from uml_generator.evalutation.plantuml_parser import Graph

# A -- B -- C
GRAPH_A = Graph(
    adjacency_matrix=[
        [0, 1, 0],
        [1, 0, 1],
        [0, 1, 0],
    ],
    node_names=["A", "B", "C"],
)

# A -- B -- C plus A -- C
GRAPH_B = Graph(
    adjacency_matrix=[
        [0, 1, 1],
        [1, 0, 1],
        [1, 1, 0],
    ],
    node_names=["A", "B", "C"],
)

# A -- B -- C plus an isolated D
GRAPH_C = Graph(
    adjacency_matrix=[
        [0, 1, 0, 0],
        [1, 0, 1, 0],
        [0, 1, 0, 0],
        [0, 0, 0, 0],
    ],
    node_names=["A", "B", "C", "D"],
)


class OneHotEmbedder:
    """Deterministic embedder: one orthogonal direction per distinct text."""

    def __init__(self) -> None:
        self.vocabulary: dict[str, int] = {}
        self.calls: list[list[str]] = []

    def encode(self, sentences, *, convert_to_tensor=False, show_progress_bar=False,
               normalize_embeddings=False):
        texts = [sentences] if isinstance(sentences, str) else list(sentences)
        self.calls.append(texts)
        vectors = np.zeros((len(texts), 16), dtype=np.float32)
        for row, text in enumerate(texts):
            vectors[row, self.vocabulary.setdefault(text, len(self.vocabulary))] = 1.0
        return torch.from_numpy(vectors) if convert_to_tensor else vectors


@pytest.fixture(autouse=True)
def fast_matching(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(GraphSimilarity.MATCHING_CONFIG, "steps", 300)


def identity_mask(first: Graph, second: Graph) -> torch.Tensor:
    """Mask with 1 where the node names are equal (rows: second graph, columns: first)."""
    return torch.tensor(
        [[1.0 if a == b else 0.0 for a in first.node_names] for b in second.node_names]
    )


def test_identical_graphs_have_similarity_one() -> None:
    score = GraphSimilarity().compute_similarity_pair(
        GRAPH_A, GRAPH_A, identity_mask(GRAPH_A, GRAPH_A)
    )

    assert score == pytest.approx(1.0)


def test_different_structure_lowers_similarity() -> None:
    score = GraphSimilarity().compute_similarity_pair(
        GRAPH_A, GRAPH_B, identity_mask(GRAPH_A, GRAPH_B)
    )

    assert 0.0 < score < 1.0


def test_extra_isolated_node_is_handled() -> None:
    score = GraphSimilarity().compute_similarity_pair(
        GRAPH_A, GRAPH_C, identity_mask(GRAPH_A, GRAPH_C)
    )

    assert 0.0 < score < 1.0


def test_empty_mask_matches_nothing() -> None:
    score = GraphSimilarity().compute_similarity_pair(GRAPH_A, GRAPH_A, torch.zeros(3, 3))

    assert score == pytest.approx(0.0)


def test_matrix_sim_is_cosine_of_matrices() -> None:
    assert GraphSimilarity.matrix_sim(torch.eye(3), torch.eye(3)) == pytest.approx(1.0)
    assert GraphSimilarity.matrix_sim(torch.eye(2), torch.tensor([[0.0, 1.0], [1.0, 0.0]])) == 0.0


def test_mask_uses_injected_embedder() -> None:
    embedder = OneHotEmbedder()
    mask = GraphSimilarityMask(EvaluationConfig(embedding_model="unused"), embedder=embedder)

    result = mask.compute_mask(first_graph=GRAPH_A, second_graph=GRAPH_C)

    assert result.shape == (4, 3)  # rows: second graph, columns: first graph
    assert embedder.calls == [GRAPH_A.node_names, GRAPH_C.node_names]
    # each shared name is matched best with itself
    assert torch.argmax(result[:3], dim=1).tolist() == [0, 1, 2]


def test_graph_similarity_pair_with_injected_embedder() -> None:
    diagram = "@startuml\n[Order Service] -- Order_I\n[Shop Frontend] --( Order_I\n@enduml"

    score = compute_graph_similarity_pair(
        diagram,
        diagram,
        embedding_model="unused",
        embedder=OneHotEmbedder(),
    )

    assert score == pytest.approx(1.0)
