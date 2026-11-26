import math
import unittest

from uml_generator.evalutation.heuristics import (
    HEURISTIC_KEYS,
    HEURISTIC_METRICS,
    Direction,
    HeuristicsConfig,
    build_dependency_graph,
    compute_heuristics,
    compute_heuristics_from_text,
    extract_component_interfaces,
)
from uml_generator.evalutation.plantuml_parser import Parser, ParserError


def diagram(*relations: str) -> str:
    return "@startuml\n" + "\n".join(relations) + "\n@enduml"


# A -> B -> C (A requires X_I provided by B, B requires Y_I provided by C)
CHAIN = diagram("[A] --( X_I", "[B] -- X_I", "[B] --( Y_I", "[C] -- Y_I")

# A -> B -> C -> A
CYCLE = diagram(
    "[A] --( X_I",
    "[B] -- X_I",
    "[B] --( Y_I",
    "[C] -- Y_I",
    "[C] --( Z_I",
    "[A] -- Z_I",
)

# L1..L4 -> H
STAR = diagram(
    "[H] -- X_I",
    "[L1] --( X_I",
    "[L2] --( X_I",
    "[L3] --( X_I",
    "[L4] --( X_I",
)

# A -> B, A -> C, B -> D, C -> D
DIAMOND = diagram(
    "[A] --( B_I",
    "[A] --( C_I",
    "[B] -- B_I",
    "[C] -- C_I",
    "[B] --( D_I",
    "[C] --( D_I",
    "[D] -- D_I",
)

# A -> B -> C -> D
PATH4 = diagram(
    "[A] --( B_I",
    "[B] -- B_I",
    "[B] --( C_I",
    "[C] -- C_I",
    "[C] --( D_I",
    "[D] -- D_I",
)


class TestDependencyGraph(unittest.TestCase):
    def graph(self, text):
        return build_dependency_graph(extract_component_interfaces(Parser(text=text).parse()))

    def test_consumer_depends_on_provider(self):
        self.assertEqual(sorted(self.graph(CHAIN).edges), [("A", "B"), ("B", "C")])

    def test_multiple_providers(self):
        graph = self.graph(diagram("[A] --( X_I", "[B] -- X_I", "[C] -- X_I"))
        self.assertEqual(sorted(graph.edges), [("A", "B"), ("A", "C")])

    def test_own_interface_creates_no_self_loop(self):
        graph = self.graph(diagram("[A] -- X_I", "[A] --( X_I", "[B] --( X_I"))
        self.assertEqual(sorted(graph.edges), [("B", "A")])

    def test_component_relations_and_duplicates(self):
        graph = self.graph(diagram("[A] --( [B]", "[A] -- [B]", "[B] -- [C]", "[C] -- [C]", "X_I -- Y_I"))
        self.assertEqual(sorted(graph.edges), [("A", "B"), ("B", "C")])

    def test_interface_written_first(self):
        graph = self.graph(diagram("X_I -- [B]", "[A] --( X_I"))
        self.assertEqual(sorted(graph.edges), [("A", "B")])


class TestHeuristics(unittest.TestCase):
    def assertMetrics(self, values, expected):
        for key, value in expected.items():
            with self.subTest(key=key):
                if isinstance(value, float) and math.isnan(value):
                    self.assertTrue(math.isnan(values[key]), f"{key}={values[key]}")
                else:
                    self.assertAlmostEqual(values[key], value, places=6)

    def test_keys_and_metadata(self):
        values = compute_heuristics_from_text(CHAIN)
        self.assertEqual(tuple(values), HEURISTIC_KEYS)
        self.assertEqual(len(set(HEURISTIC_KEYS)), len(HEURISTIC_KEYS))
        directions = {metric.key: metric.direction for metric in HEURISTIC_METRICS}
        self.assertEqual(directions["dependency_cycles"], Direction.LOWER)
        self.assertEqual(directions["redundant_paths"], Direction.HIGHER)
        self.assertEqual(directions["num_components"], Direction.CONTEXT)

    def test_chain(self):
        values = compute_heuristics_from_text(CHAIN)
        self.assertMetrics(
            values,
            {
                "num_components": 3,
                "num_interfaces": 2,
                "num_connectors": 2,
                "avg_connectors_per_component": 2 / 3,
                "degree_mean": 4 / 3,
                "degree_max": 2,
                "density": 2 / 6,
                "avg_path_length": 4 / 3,
                "diameter": 2,
                "fan_in_max": 1,
                "fan_out_max": 1,
                "dependency_cycles": 0,
                "cyclic_component_ratio": 0,
                "dependency_depth_mean": 1,
                "dependency_depth_max": 2,
                "max_dependency_depth": 2,
                "transitive_coupling_mean": 1 / 3,
                "transitive_coupling_max": 1,
                "transitive_coupling_normalized_mean": 1 / 6,
                "ripple_effect_mean": 1,
                "ripple_effect_max": 2,
                "layer_violations": float("nan"),
                "degree_centrality_max": 1,
                "betweenness_centrality_max": 0.5,
                "closeness_centrality_max": 2 / 3,
                "closeness_centrality_mean": (2 / 3 + 1 / 2 + 0) / 3,
                "neighborhood_similarity_mean": 0,
                "component_cohesion_mean": 1,
                "unused_interfaces": 0,
                "unresolved_dependencies": 0,
                "single_points_of_failure": 1,
                "articulation_points": 1,
                "redundant_paths": 1,
                "vertex_connectivity": 1,
                "edge_connectivity": 1,
                "orphan_components": 0,
                "dead_end_components": 1,
                "propagation_cost": 0.5,
                "change_impact_mean": 1,
                "max_change_impact": 2,
                "dependency_concentration": 1 / 3,
                "fan_out_cv": math.sqrt(2 / 9) / (2 / 3),
                "weakly_connected_components": 1,
                "strongly_connected_components": 3,
                "non_trivial_scc_ratio": 0,
                "clustering_coefficient": 0,
                "assortativity": -1,
                "core_number_max": 1,
            },
        )

    def test_cycle(self):
        values = compute_heuristics_from_text(CYCLE)
        self.assertMetrics(
            values,
            {
                "num_connectors": 3,
                "density": 0.5,
                "avg_path_length": 1.5,
                "diameter": 2,
                "dependency_cycles": 1,
                "cyclic_component_ratio": 1,
                "non_trivial_scc_ratio": 1,
                "strongly_connected_components": 1,
                "max_dependency_depth": 2,
                "ripple_effect_max": 2,
                "transitive_coupling_mean": 1,
                "propagation_cost": 1,
                "closeness_centrality_mean": 2 / 3,
                "single_points_of_failure": 3,
                "articulation_points": 0,
                "vertex_connectivity": 2,
                "edge_connectivity": 2,
                "redundant_paths": 1,
                "dead_end_components": 0,
                "hub_components": 0,
                "clustering_coefficient": 1,
                "assortativity": float("nan"),
                "core_number_max": 2,
                "dependency_concentration": 0,
                "fan_out_cv": 0,
            },
        )

    def test_star(self):
        values = compute_heuristics_from_text(STAR)
        self.assertMetrics(
            values,
            {
                "num_components": 5,
                "num_connectors": 4,
                "degree_max": 4,
                "fan_in_max": 4,
                "fan_out_max": 1,
                "hub_components": 1,
                "god_components": 1,
                "excessive_fan_in": 0,
                "dead_end_components": 1,
                "interface_fan_out_mean": 4,
                "provided_interfaces_max": 1,
                "required_interfaces_mean": 0.8,
                "articulation_points": 1,
                "single_points_of_failure": 0,
                "vertex_connectivity": 1,
                "assortativity": -1,
                "dependency_concentration": 0.2,
                "fan_out_cv": 0.5,
                "ripple_effect_max": 1,
                "max_change_impact": 4,
                "betweenness_centrality_max": 0,
            },
        )
        self.assertGreater(values["pagerank_max"], 0.2)
        strict = compute_heuristics_from_text(STAR, HeuristicsConfig(excessive_fan_in_threshold=3))
        self.assertEqual(strict["excessive_fan_in"], 1)

    def test_empty(self):
        values = compute_heuristics_from_text(diagram())
        self.assertEqual(values["num_components"], 0)
        self.assertEqual(values["num_connectors"], 0)
        self.assertTrue(math.isnan(values["density"]))
        self.assertTrue(math.isnan(values["modularity"]))
        self.assertTrue(math.isnan(values["orphan_components"]))

    def test_single_component(self):
        values = compute_heuristics_from_text(diagram("[A] -- X_I"))
        self.assertMetrics(
            values,
            {
                "num_components": 1,
                "num_connectors": 0,
                "density": float("nan"),
                "avg_path_length": float("nan"),
                "degree_max": 0,
                "degree_centrality_mean": float("nan"),
                "orphan_components": 1,
                "unused_interfaces": 1,
                "unused_interface_ratio": 1,
                "vertex_connectivity": 0,
                "redundant_paths": float("nan"),
                "pagerank_max": 1,
                "weakly_connected_components": 1,
                "max_dependency_depth": 0,
            },
        )

    def test_orphan_and_unused_interface(self):
        values = compute_heuristics_from_text(diagram("[A] -- X_I", "[B] --( Y_I", "[C] -- Y_I"))
        self.assertMetrics(
            values,
            {
                "orphan_components": 1,
                "unused_interfaces": 1,
                "unused_interface_ratio": 0.5,
                "weakly_connected_components": 2,
                "vertex_connectivity": 0,
                "edge_connectivity": 0,
                "num_modules": 2,
                "inter_module_coupling": 0,
                "cut_ratio_mean": 0,
            },
        )

    def test_unresolved_dependency(self):
        values = compute_heuristics_from_text(diagram("[A] --( Z_I", "[A] --( X_I", "[B] -- X_I"))
        self.assertMetrics(
            values,
            {
                "num_connectors": 1,
                "unresolved_dependencies": 1,
                "unresolved_dependency_ratio": 0.5,
                "required_interfaces_max": 2,
            },
        )

    def test_own_interface_is_resolved_but_not_consumed(self):
        values = compute_heuristics_from_text(diagram("[A] -- X_I", "[A] --( X_I", "[B] -- Y_I"))
        self.assertMetrics(values, {"unresolved_dependencies": 0, "unused_interfaces": 2, "num_connectors": 0})

    def test_modules_and_layers(self):
        values = compute_heuristics_from_text(
            PATH4,
            modules={"A": "m1", "B": "m1", "C": "m2", "D": "m2"},
            layers={"A": 2, "B": 1, "C": 0, "D": 1},
        )
        self.assertMetrics(
            values,
            {
                "num_modules": 2,
                "inter_module_coupling": 1 / 3,
                "intra_module_cohesion": 2 / 3,
                "external_coupling_ratio": 1 / 3,
                "afferent_coupling_max": 1,
                "efferent_coupling_max": 1,
                "instability_mean": 0.5,
                "modularity": 1 / 6,
                "module_modularity_ratio_mean": 0.5,
                "cut_ratio_mean": 0.25,
                "layer_violations": 1,
                "layer_violation_ratio": 1 / 3,
            },
        )
        subsystems = compute_heuristics_from_text(PATH4, subsystems={c: "s" for c in "ABCD"})
        self.assertEqual(subsystems["external_coupling_ratio"], 0)

    def test_strict_layering(self):
        layers = {"A": 3, "B": 1, "C": 1, "D": 0}
        relaxed = compute_heuristics_from_text(PATH4, layers=layers)
        strict = compute_heuristics_from_text(PATH4, HeuristicsConfig(strict_layering=True), layers=layers)
        self.assertEqual(relaxed["layer_violations"], 0)
        self.assertEqual(strict["layer_violations"], 1)

    def test_diamond_redundancy(self):
        values = compute_heuristics_from_text(DIAMOND)
        self.assertMetrics(
            values,
            {
                "redundant_paths": 6 / 5,
                "single_points_of_failure": 0,
                "articulation_points": 0,
                "vertex_connectivity": 2,
                "max_dependency_depth": 2,
                "transitive_coupling_max": 1,
            },
        )
        designated = HeuristicsConfig(redundant_paths_source="A", redundant_paths_target="D")
        self.assertEqual(compute_heuristics_from_text(DIAMOND, designated)["redundant_paths"], 2)

    def test_dense_cluster(self):
        clique = diagram(*(f"[{c}] -- {c}_I" for c in "ABCD"), *(f"[{c}] --( {d}_I" for c in "ABCD" for d in "ABCD" if c < d))
        values = compute_heuristics_from_text(clique, modules={c: "m" for c in "ABCD"})
        self.assertMetrics(values, {"density": 0.5, "dense_clusters": 1, "dense_cluster_ratio": 1})
        self.assertEqual(compute_heuristics_from_text(PATH4, modules={c: "m" for c in "ABCD"})["dense_clusters"], 0)

    def test_deterministic(self):
        text = diagram(*(f"[C{i}] -- I{i}_I" for i in range(8)), *(f"[C{i}] --( I{(i * 3 + 1) % 8}_I" for i in range(8)))
        first = compute_heuristics_from_text(text)
        second = compute_heuristics(Parser(text=text).parse())
        self.assertEqual(
            {k: v for k, v in first.items() if not math.isnan(v)},
            {k: v for k, v in second.items() if not math.isnan(v)},
        )

    def test_invalid_syntax_raises(self):
        with self.assertRaises(ParserError):
            compute_heuristics_from_text("@startuml\n[A] as X\n@enduml")


if __name__ == "__main__":
    unittest.main()
