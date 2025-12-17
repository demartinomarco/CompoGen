import unittest

from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_parser import Graph

# Graph A: 3 components, chain structure
# A -- B -- C

graph_a = Graph(
    adjacency_matrix=[
        [0, 1, 0],
        [1, 0, 1],
        [0, 1, 0],
    ],
    component_names=["A", "B", "C"],
)


# Graph B: same components, but one extra edge
# A -- B -- C
#  \________/

graph_b = Graph(
    adjacency_matrix=[
        [0, 1, 1],
        [1, 0, 1],
        [1, 1, 0],
    ],
    component_names=["A", "B", "C"],
)


# Graph C: similar to A, but with an extra isolated node D
# A -- B -- C    D

graph_c = Graph(
    adjacency_matrix=[
        [0, 1, 0, 0],
        [1, 0, 1, 0],
        [0, 1, 0, 0],
        [0, 0, 0, 0],
    ],
    component_names=["A", "B", "C", "D"],
)


class TestGraphSimilarity(unittest.TestCase):

    def test_similar_graphs_not_equal(self):
        """
        Graph A vs Graph B
        Same nodes, slightly different structure.
        Expect low but non-zero loss.
        """
        sim = GraphSimilarity(graph_a, graph_b)
        score = sim.compute_similarity()

        self.assertGreater(score, 0.0)
        self.assertLess(score, 0.5)

    def test_padding_with_extra_node(self):
        """
        Graph A vs Graph C
        One graph has an extra isolated component.
        Padding should allow comparison.
        """
        sim = GraphSimilarity(graph_a, graph_c)
        score = sim.compute_similarity()

        self.assertGreater(score, 0.0)

    def test_identical_graphs_similarity_zero(self):
        """
        Sanity check: identical graphs should converge to ~0 loss.
        """
        sim = GraphSimilarity(graph_a, graph_a)
        score = sim.compute_similarity()

        self.assertLess(score, 1e-3)
