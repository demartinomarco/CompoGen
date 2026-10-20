"""Structural heuristics (size, coupling, modularity, smells, ...) of component diagrams.

The diagrams only contain components, interfaces and two relations, so the metrics are
computed on two views of a diagram:

* the bipartite component-interface view: ``[A] -- I`` means that ``A`` provides ``I``
  and ``[A] --( I`` means that ``A`` requires ``I``; the relation decides the role, also
  when the interface is written first;
* the component dependency graph: a directed simple graph over the components with an
  edge ``u -> v`` whenever ``u`` requires an interface provided by ``v`` (one edge per
  provider when an interface has several providers). Component-to-component relations
  (``[A] -- [B]`` or ``[A] --( [B]``) are direct dependencies of the written source on the
  written target; interface-to-interface relations are ignored. Self-loops are dropped:
  a component requiring an interface it provides itself creates no edge, but the
  interface counts as resolved. Duplicated relations are counted once.

Modules and layers are not part of the diagrams. Modules can be given as a partition
(component -> module name); by default they are the Louvain communities of the undirected
dependency graph (fixed seed). Layer metrics need an explicit layer assignment
(component -> level, higher levels may depend on lower or equal ones) and are NaN otherwise.

Undefined values (empty denominators, no reachable pairs, no modules, ...) are NaN.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

import networkx as nx
import numpy as np
from networkx.algorithms.connectivity import build_auxiliary_node_connectivity, local_node_connectivity
from networkx.algorithms.flow import build_residual_network

from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, NodeType, Parser, RelationType

NAN = float("nan")


class Direction(Enum):
    HIGHER = "higher"
    LOWER = "lower"
    CONTEXT = "context-dependent"


@dataclass(frozen=True)
class HeuristicMetric:
    key: str
    category: str
    name: str
    direction: Direction
    # False for the starred directions of the reference table (usually, but not always, preferable).
    strict: bool = True


def _metric(key: str, category: str, name: str, direction: str) -> HeuristicMetric:
    strict = not direction.endswith("*")
    value = {"Higher": Direction.HIGHER, "Lower": Direction.LOWER}.get(direction.rstrip("*"), Direction.CONTEXT)
    return HeuristicMetric(key, category, name, value, strict)


HEURISTIC_METRICS: tuple[HeuristicMetric, ...] = (
    _metric("num_components", "Size", "Number of components", "Context"),
    _metric("num_interfaces", "Size", "Number of interfaces", "Context"),
    _metric("num_connectors", "Size", "Number of connectors", "Context"),
    _metric("avg_connectors_per_component", "Size", "Average connectors per component", "Lower*"),
    _metric("degree_mean", "Size", "Component degree (mean)", "Lower*"),
    _metric("degree_max", "Size", "Component degree (max)", "Lower*"),
    _metric("density", "Complexity", "Graph density", "Lower*"),
    _metric("avg_path_length", "Complexity", "Average path length", "Lower*"),
    _metric("diameter", "Complexity", "Architecture diameter", "Lower*"),
    _metric("fan_in_mean", "Coupling", "Fan-in (mean)", "Context"),
    _metric("fan_in_max", "Coupling", "Fan-in (max)", "Context"),
    _metric("fan_out_mean", "Coupling", "Fan-out (mean)", "Lower*"),
    _metric("fan_out_max", "Coupling", "Fan-out (max)", "Lower*"),
    _metric("afferent_coupling_mean", "Coupling", "Afferent coupling (Ca, module mean)", "Context"),
    _metric("afferent_coupling_max", "Coupling", "Afferent coupling (Ca, module max)", "Context"),
    _metric("efferent_coupling_mean", "Coupling", "Efferent coupling (Ce, module mean)", "Lower*"),
    _metric("efferent_coupling_max", "Coupling", "Efferent coupling (Ce, module max)", "Lower*"),
    _metric("instability_mean", "Coupling", "Instability (module mean)", "Context"),
    _metric("external_coupling_ratio", "Coupling", "External coupling ratio", "Lower*"),
    _metric("dependency_cycles", "Dependency", "Dependency cycles", "Lower"),
    _metric("cyclic_component_ratio", "Dependency", "Cyclic component ratio", "Lower"),
    _metric("dependency_depth_mean", "Dependency", "Dependency depth (mean)", "Lower*"),
    _metric("dependency_depth_max", "Dependency", "Dependency depth (max)", "Lower*"),
    _metric("max_dependency_depth", "Dependency", "Maximum dependency depth", "Lower*"),
    _metric("transitive_coupling_mean", "Dependency", "Transitive coupling (mean)", "Lower*"),
    _metric("transitive_coupling_max", "Dependency", "Transitive coupling (max)", "Lower*"),
    _metric("transitive_coupling_normalized_mean", "Dependency", "Transitive coupling (normalized mean)", "Lower*"),
    _metric("ripple_effect_mean", "Dependency", "Ripple-effect size (mean)", "Lower*"),
    _metric("ripple_effect_max", "Dependency", "Ripple-effect size (max)", "Lower*"),
    _metric("layer_violations", "Dependency", "Layer violations", "Lower"),
    _metric("layer_violation_ratio", "Dependency", "Layer violation ratio", "Lower"),
    _metric("degree_centrality_mean", "Centrality", "Degree centrality (mean)", "Context"),
    _metric("degree_centrality_max", "Centrality", "Degree centrality (max)", "Context"),
    _metric("betweenness_centrality_mean", "Centrality", "Betweenness centrality (mean)", "Context"),
    _metric("betweenness_centrality_max", "Centrality", "Betweenness centrality (max)", "Context"),
    _metric("closeness_centrality_mean", "Centrality", "Closeness centrality (mean)", "Context"),
    _metric("closeness_centrality_max", "Centrality", "Closeness centrality (max)", "Context"),
    _metric("pagerank_max", "Centrality", "PageRank (max)", "Context"),
    _metric("num_modules", "Modularity", "Number of modules", "Context"),
    _metric("modularity", "Modularity", "Newman-Girvan modularity", "Higher*"),
    _metric("inter_module_coupling", "Modularity", "Inter-module coupling", "Lower*"),
    _metric("intra_module_cohesion", "Modularity", "Intra-module cohesion", "Higher*"),
    _metric("module_modularity_ratio_mean", "Modularity", "Module modularity ratio (mean)", "Higher*"),
    _metric("cut_ratio_mean", "Modularity", "Cut ratio (mean)", "Lower*"),
    _metric("component_cohesion_mean", "Cohesion", "Component cohesion (mean)", "Higher"),
    _metric("neighborhood_similarity_mean", "Cohesion", "Neighborhood similarity (mean)", "Context"),
    _metric("provided_interfaces_mean", "Interfaces", "Provided interfaces/component (mean)", "Context"),
    _metric("provided_interfaces_max", "Interfaces", "Provided interfaces/component (max)", "Context"),
    _metric("required_interfaces_mean", "Interfaces", "Required interfaces/component (mean)", "Lower*"),
    _metric("required_interfaces_max", "Interfaces", "Required interfaces/component (max)", "Lower*"),
    _metric("interface_fan_out_mean", "Interfaces", "Interface fan-out (mean)", "Context"),
    _metric("interface_fan_out_max", "Interfaces", "Interface fan-out (max)", "Context"),
    _metric("unused_interfaces", "Interfaces", "Unused interfaces", "Lower"),
    _metric("unused_interface_ratio", "Interfaces", "Unused-interface ratio", "Lower"),
    _metric("unresolved_dependencies", "Interfaces", "Unresolved dependencies", "Lower"),
    _metric("unresolved_dependency_ratio", "Interfaces", "Unresolved-dependency ratio", "Lower"),
    _metric("single_points_of_failure", "Reliability", "Single points of failure", "Lower"),
    _metric("articulation_points", "Reliability", "Articulation points", "Lower"),
    _metric("redundant_paths", "Reliability", "Redundant paths", "Higher"),
    _metric("vertex_connectivity", "Reliability", "Vertex connectivity", "Higher"),
    _metric("edge_connectivity", "Reliability", "Edge connectivity", "Higher"),
    _metric("hub_components", "Architecture smells", "Hub components", "Lower*"),
    _metric("god_components", "Architecture smells", "God components", "Lower"),
    _metric("orphan_components", "Architecture smells", "Orphan components", "Lower"),
    _metric("dead_end_components", "Architecture smells", "Dead-end components", "Lower*"),
    _metric("excessive_fan_out", "Architecture smells", "Excessive fan-out", "Lower"),
    _metric("excessive_fan_in", "Architecture smells", "Excessive fan-in", "Lower*"),
    _metric("dense_clusters", "Architecture smells", "Dense dependency clusters", "Lower*"),
    _metric("dense_cluster_ratio", "Architecture smells", "Dense dependency clusters (proportion)", "Lower*"),
    _metric("propagation_cost", "Maintainability", "Propagation cost", "Lower"),
    _metric("change_impact_mean", "Maintainability", "Change impact (mean)", "Lower*"),
    _metric("max_change_impact", "Maintainability", "Maximum change impact", "Lower*"),
    _metric("dependency_concentration", "Maintainability", "Dependency concentration (Gini of fan-out)", "Lower*"),
    _metric("fan_out_cv", "Maintainability", "Fan-out coefficient of variation", "Lower*"),
    _metric("weakly_connected_components", "Graph quality", "Weakly connected components", "Context"),
    _metric("strongly_connected_components", "Graph quality", "Strongly connected components", "Context"),
    _metric("non_trivial_scc_ratio", "Graph quality", "Non-trivial SCC ratio", "Lower"),
    _metric("clustering_coefficient", "Graph quality", "Clustering coefficient", "Context"),
    _metric("assortativity", "Graph quality", "Assortativity", "Context"),
    _metric("core_number_mean", "Graph quality", "Average k-core number", "Context"),
    _metric("core_number_max", "Graph quality", "Maximum k-core number", "Context"),
)

HEURISTIC_KEYS: tuple[str, ...] = tuple(metric.key for metric in HEURISTIC_METRICS)


@dataclass(frozen=True)
class HeuristicsConfig:
    """Thresholds and defaults of the heuristics.

    A threshold set to None is relative to the diagram: mean + ``outlier_std_factor``
    population standard deviations of the per-component values (the usual statistical
    outlier rule); a component is flagged when its value is strictly above the threshold.
    """

    outlier_std_factor: float = 1.0
    # Hub: total degree (fan-in + fan-out) above the threshold.
    hub_degree_threshold: float | None = None
    # God: total degree and number of provided interfaces both above their thresholds.
    god_degree_threshold: float | None = None
    god_provided_interfaces_threshold: float | None = None
    # Fixed by default: 7 is the short-term memory cap used for coupling smells by Lanza & Marinescu.
    excessive_fan_in_threshold: float | None = 7
    excessive_fan_out_threshold: float | None = 7
    # Dense cluster: module with at least min_size components and undirected density above the threshold.
    dense_cluster_min_size: int = 4
    dense_cluster_density_threshold: float = 0.5
    community_seed: int = 42
    community_resolution: float = 1.0
    # Layers: a dependency must not point to a higher layer; strict layering also forbids skipping layers.
    strict_layering: bool = False
    # Redundant paths between designated components; mean over all reachable ordered pairs when unset.
    redundant_paths_source: str | None = None
    redundant_paths_target: str | None = None
    pagerank_alpha: float = 0.85


@dataclass(frozen=True)
class ComponentInterfaces:
    components: tuple[str, ...]
    interfaces: tuple[str, ...]
    provided: dict[str, frozenset[str]]
    required: dict[str, frozenset[str]]
    direct_dependencies: frozenset[tuple[str, str]]

    def providers(self, interface: str) -> set[str]:
        return {c for c in self.components if interface in self.provided[c]}

    def consumers(self, interface: str) -> set[str]:
        return {c for c in self.components if interface in self.required[c]}


def extract_component_interfaces(diagram: ComponentDiagram) -> ComponentInterfaces:
    components = sorted(name for name, node in diagram.nodes.items() if node.type == NodeType.COMPONENT)
    interfaces = sorted(name for name, node in diagram.nodes.items() if node.type == NodeType.INTERFACE)
    provided: dict[str, set[str]] = {c: set() for c in components}
    required: dict[str, set[str]] = {c: set() for c in components}
    direct: set[tuple[str, str]] = set()

    for edge in diagram.edges:
        source_type = diagram.nodes[edge.source].type
        target_type = diagram.nodes[edge.target].type
        if source_type == NodeType.COMPONENT and target_type == NodeType.COMPONENT:
            if edge.source != edge.target:
                direct.add((edge.source, edge.target))
            continue
        if source_type == target_type:
            continue
        component, interface = (
            (edge.source, edge.target) if source_type == NodeType.COMPONENT else (edge.target, edge.source)
        )
        roles = provided if edge.relation == RelationType.EXTENDS else required
        roles[component].add(interface)

    return ComponentInterfaces(
        components=tuple(components),
        interfaces=tuple(interfaces),
        provided={c: frozenset(i) for c, i in provided.items()},
        required={c: frozenset(i) for c, i in required.items()},
        direct_dependencies=frozenset(direct),
    )


def build_dependency_graph(info: ComponentInterfaces) -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_nodes_from(info.components)
    providers: dict[str, list[str]] = {}
    for component in info.components:
        for interface in info.provided[component]:
            providers.setdefault(interface, []).append(component)

    edges = set(info.direct_dependencies)
    for consumer in info.components:
        for interface in info.required[consumer]:
            edges.update((consumer, provider) for provider in providers.get(interface, []) if provider != consumer)
    graph.add_edges_from(sorted(edges))
    return graph


def detect_modules(graph: nx.DiGraph, config: HeuristicsConfig = HeuristicsConfig()) -> dict[str, str]:
    """Default module partition: Louvain communities of the undirected dependency graph."""
    undirected = _undirected(graph)
    communities = nx.community.louvain_communities(
        undirected,
        resolution=config.community_resolution,
        seed=config.community_seed,
    )
    ordered = sorted((sorted(community) for community in communities), key=lambda c: c[0])
    return {component: f"module_{i}" for i, community in enumerate(ordered) for component in community}


def compute_heuristics(
    diagram: ComponentDiagram,
    config: HeuristicsConfig = HeuristicsConfig(),
    *,
    modules: Mapping[str, str] | None = None,
    subsystems: Mapping[str, str] | None = None,
    layers: Mapping[str, int] | None = None,
) -> dict[str, float]:
    """Computes every metric of ``HEURISTIC_METRICS`` (keys in ``HEURISTIC_KEYS`` order).

    ``modules`` and ``subsystems`` map components to group names (components that are not
    mapped form singleton groups); ``modules`` defaults to ``detect_modules`` and
    ``subsystems`` (used by the external coupling ratio only) defaults to ``modules``.
    ``layers`` maps components to levels; dependencies with an unmapped end are not checked.
    """
    info = extract_component_interfaces(diagram)
    graph = build_dependency_graph(info)

    if modules is None:
        modules = detect_modules(graph, config)
    module_of = _complete_partition(info.components, modules)
    subsystem_of = module_of if subsystems is None else _complete_partition(info.components, subsystems)

    values: dict[str, float] = {}
    values.update(_size_metrics(graph, info))
    values.update(_complexity_metrics(graph))
    values.update(_coupling_metrics(graph, module_of, subsystem_of))
    values.update(_dependency_metrics(graph, layers, config))
    values.update(_centrality_metrics(graph, config))
    values.update(_modularity_metrics(graph, module_of))
    values.update(_cohesion_metrics(graph, info))
    values.update(_interface_metrics(info))
    values.update(_reliability_metrics(graph, config))
    values.update(_smell_metrics(graph, info, module_of, config))
    values.update(_maintainability_metrics(graph))
    values.update(_graph_quality_metrics(graph))
    return {key: float(values[key]) for key in HEURISTIC_KEYS}


def compute_heuristics_from_text(
    text: str,
    config: HeuristicsConfig = HeuristicsConfig(),
    **kwargs,
) -> dict[str, float]:
    """Extracts and parses a PlantUML diagram (raises ``ParserError``) and computes its heuristics."""
    diagram = Parser(text=PlantUMLExtractor.extract(text)).parse()
    return compute_heuristics(diagram, config, **kwargs)


def nan_heuristics() -> dict[str, float]:
    return {key: NAN for key in HEURISTIC_KEYS}


# ---------- helpers ----------


def _undirected(graph: nx.DiGraph) -> nx.Graph:
    undirected = nx.Graph()
    undirected.add_nodes_from(graph.nodes)
    undirected.add_edges_from(graph.edges)
    return undirected


def _complete_partition(components: Iterable[str], partition: Mapping[str, str]) -> dict[str, str]:
    return {c: partition[c] if c in partition else f"__singleton__{c}" for c in components}


def _groups(partition: Mapping[str, str]) -> dict[str, set[str]]:
    groups: dict[str, set[str]] = {}
    for component, group in partition.items():
        groups.setdefault(group, set()).add(component)
    return groups


def _mean(values: Iterable[float]) -> float:
    values = list(values)
    return float(np.mean(values)) if values else NAN


def _max(values: Iterable[float]) -> float:
    values = list(values)
    return float(max(values)) if values else NAN


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else NAN


def _mean_max(prefix: str, values: Iterable[float]) -> dict[str, float]:
    values = list(values)
    return {f"{prefix}_mean": _mean(values), f"{prefix}_max": _max(values)}


def _threshold(values: list[float], fixed: float | None, config: HeuristicsConfig) -> float:
    if fixed is not None:
        return fixed
    if not values:
        return NAN
    return float(np.mean(values) + config.outlier_std_factor * np.std(values))


def _count_above(values: list[float], threshold: float) -> int:
    return sum(value > threshold for value in values)


def _distances(graph: nx.DiGraph) -> dict[str, dict[str, int]]:
    """Shortest-path lengths to the reachable components (excluding the component itself)."""
    return {
        source: {target: d for target, d in lengths.items() if target != source}
        for source, lengths in nx.all_pairs_shortest_path_length(graph)
    }


def _reachable_pairs(graph: nx.DiGraph) -> int:
    return sum(len(nx.descendants(graph, node)) for node in graph.nodes)


def _gini(values: list[float]) -> float:
    if not values or sum(values) == 0:
        return NAN
    x = np.asarray(values, dtype=float)
    return float(np.abs(x[:, None] - x[None, :]).sum() / (2 * len(x) ** 2 * x.mean()))


# ---------- metric groups ----------


def _size_metrics(graph: nx.DiGraph, info: ComponentInterfaces) -> dict[str, float]:
    n = graph.number_of_nodes()
    m = graph.number_of_edges()
    return {
        "num_components": n,
        "num_interfaces": len(info.interfaces),
        "num_connectors": m,
        "avg_connectors_per_component": _ratio(m, n),
        **_mean_max("degree", [d for _, d in graph.degree]),
    }


def _complexity_metrics(graph: nx.DiGraph) -> dict[str, float]:
    n = graph.number_of_nodes()
    lengths = [d for targets in _distances(graph).values() for d in targets.values()]
    return {
        "density": _ratio(graph.number_of_edges(), n * (n - 1)),
        "avg_path_length": _mean(lengths),
        "diameter": _max(lengths),
    }


def _coupling_metrics(
    graph: nx.DiGraph,
    module_of: Mapping[str, str],
    subsystem_of: Mapping[str, str],
) -> dict[str, float]:
    afferent: dict[str, set[str]] = {module: set() for module in set(module_of.values())}
    efferent: dict[str, set[str]] = {module: set() for module in set(module_of.values())}
    for u, v in graph.edges:
        if module_of[u] != module_of[v]:
            afferent[module_of[v]].add(u)
            efferent[module_of[u]].add(v)

    ca = [len(afferent[module]) for module in sorted(afferent)]
    ce = [len(efferent[module]) for module in sorted(efferent)]
    instability = [e / (a + e) if a + e else 0.0 for a, e in zip(ca, ce)]
    external = sum(subsystem_of[u] != subsystem_of[v] for u, v in graph.edges)
    return {
        **_mean_max("fan_in", [d for _, d in graph.in_degree]),
        **_mean_max("fan_out", [d for _, d in graph.out_degree]),
        **_mean_max("afferent_coupling", ca),
        **_mean_max("efferent_coupling", ce),
        "instability_mean": _mean(instability),
        "external_coupling_ratio": _ratio(external, graph.number_of_edges()),
    }


def _dependency_metrics(
    graph: nx.DiGraph,
    layers: Mapping[str, int] | None,
    config: HeuristicsConfig,
) -> dict[str, float]:
    n = graph.number_of_nodes()
    m = graph.number_of_edges()
    cyclic = [scc for scc in nx.strongly_connected_components(graph) if len(scc) > 1]
    distances = _distances(graph)
    depth = [max(targets.values(), default=0) for targets in distances.values()]
    transitive = [sum(d >= 2 for d in targets.values()) for targets in distances.values()]
    ripple = [len(targets) for targets in distances.values()]

    violations = NAN
    if layers is not None:
        violations = sum(_violates_layering(layers, u, v, config) for u, v in graph.edges)

    return {
        "dependency_cycles": len(cyclic) if n else NAN,
        "cyclic_component_ratio": _ratio(sum(len(scc) for scc in cyclic), n),
        **_mean_max("dependency_depth", depth),
        "max_dependency_depth": _longest_simple_path(graph) if n else NAN,
        **_mean_max("transitive_coupling", transitive),
        "transitive_coupling_normalized_mean": _ratio(_mean(transitive), n - 1) if n else NAN,
        **_mean_max("ripple_effect", ripple),
        "layer_violations": violations,
        "layer_violation_ratio": _ratio(violations, m),
    }


def _violates_layering(layers: Mapping[str, int], u: str, v: str, config: HeuristicsConfig) -> bool:
    if u not in layers or v not in layers:
        return False
    drop = layers[u] - layers[v]
    return drop < 0 or (config.strict_layering and drop > 1)


def _longest_simple_path(graph: nx.DiGraph) -> int:
    """Number of edges of the longest simple directed path (exhaustive search outside DAGs)."""
    if nx.is_directed_acyclic_graph(graph):
        return nx.dag_longest_path_length(graph)

    n = graph.number_of_nodes()
    successors = {node: sorted(graph.successors(node)) for node in graph.nodes}
    best = 0

    def visit(node: str, visited: set[str], length: int) -> bool:
        nonlocal best
        best = max(best, length)
        if best == n - 1:
            return True
        for successor in successors[node]:
            if successor not in visited:
                visited.add(successor)
                if visit(successor, visited, length + 1):
                    return True
                visited.remove(successor)
        return False

    for start in sorted(graph.nodes):
        if visit(start, {start}, 0):
            break
    return best


def _centrality_metrics(graph: nx.DiGraph, config: HeuristicsConfig) -> dict[str, float]:
    n = graph.number_of_nodes()
    undirected = _undirected(graph)
    degree = [d / (n - 1) for _, d in undirected.degree] if n > 1 else []
    betweenness = list(nx.betweenness_centrality(graph, normalized=True).values()) if n else []
    # Outgoing distances (dependencies of v), with the Wasserman-Faust correction for partial reachability.
    closeness = list(nx.closeness_centrality(graph.reverse(copy=True), wf_improved=True).values()) if n else []
    pagerank = list(nx.pagerank(graph, alpha=config.pagerank_alpha).values()) if n else []
    return {
        **_mean_max("degree_centrality", degree),
        **_mean_max("betweenness_centrality", betweenness),
        **_mean_max("closeness_centrality", closeness),
        "pagerank_max": _max(pagerank),
    }


def _modularity_metrics(graph: nx.DiGraph, module_of: Mapping[str, str]) -> dict[str, float]:
    n = graph.number_of_nodes()
    m = graph.number_of_edges()
    groups = _groups(module_of)
    undirected = _undirected(graph)
    modularity = NAN
    if undirected.number_of_edges():
        modularity = nx.community.modularity(undirected, [groups[g] for g in sorted(groups)])

    intra = sum(module_of[u] == module_of[v] for u, v in graph.edges)
    ratios = []
    cut_ratios = []
    for group in sorted(groups):
        members = groups[group]
        internal = sum(u in members and v in members for u, v in graph.edges)
        crossing = sum((u in members) != (v in members) for u, v in graph.edges)
        if internal + crossing:
            ratios.append(internal / (internal + crossing))
        outside = n - len(members)
        if outside:
            cut = sum((u in members) != (v in members) for u, v in undirected.edges)
            cut_ratios.append(cut / (len(members) * outside))

    return {
        "num_modules": len(groups) if n else NAN,
        "modularity": modularity,
        "inter_module_coupling": _ratio(m - intra, m),
        "intra_module_cohesion": _ratio(intra, m),
        "module_modularity_ratio_mean": _mean(ratios),
        "cut_ratio_mean": _mean(cut_ratios),
    }


def _cohesion_metrics(graph: nx.DiGraph, info: ComponentInterfaces) -> dict[str, float]:
    # Service interface usage cohesion: how many of v's provided interfaces each consumer of v uses.
    cohesion = []
    for component in info.components:
        provided = info.provided[component]
        consumers = [c for c in info.components if c != component and info.required[c] & provided]
        if provided and consumers:
            used = sum(len(info.required[c] & provided) for c in consumers)
            cohesion.append(used / (len(consumers) * len(provided)))

    undirected = _undirected(graph)
    similarity = []
    for u, v in undirected.edges:
        nu, nv = set(undirected[u]), set(undirected[v])
        similarity.append(len(nu & nv) / len(nu | nv))

    return {
        "component_cohesion_mean": _mean(cohesion),
        "neighborhood_similarity_mean": _mean(similarity),
    }


def _interface_metrics(info: ComponentInterfaces) -> dict[str, float]:
    provided = sorted(set().union(*info.provided.values()))
    required = sorted(set().union(*info.required.values()))
    fan_out = [len(info.consumers(i) - info.providers(i)) for i in provided]
    unresolved = sum(not info.providers(i) for i in required)
    return {
        **_mean_max("provided_interfaces", [len(info.provided[c]) for c in info.components]),
        **_mean_max("required_interfaces", [len(info.required[c]) for c in info.components]),
        **_mean_max("interface_fan_out", fan_out),
        "unused_interfaces": sum(f == 0 for f in fan_out),
        "unused_interface_ratio": _ratio(sum(f == 0 for f in fan_out), len(provided)),
        "unresolved_dependencies": unresolved,
        "unresolved_dependency_ratio": _ratio(unresolved, len(required)),
    }


def _reliability_metrics(graph: nx.DiGraph, config: HeuristicsConfig) -> dict[str, float]:
    n = graph.number_of_nodes()
    if n == 0:
        return {
            key: NAN
            for key in (
                "single_points_of_failure",
                "articulation_points",
                "redundant_paths",
                "vertex_connectivity",
                "edge_connectivity",
            )
        }

    undirected = _undirected(graph)
    return {
        "single_points_of_failure": _single_points_of_failure(graph),
        "articulation_points": sum(1 for _ in nx.articulation_points(undirected)),
        "redundant_paths": _redundant_paths(graph, config),
        "vertex_connectivity": nx.node_connectivity(undirected) if n > 1 else 0,
        "edge_connectivity": nx.edge_connectivity(undirected) if n > 1 else 0,
    }


def _single_points_of_failure(graph: nx.DiGraph) -> int:
    """Components whose removal makes some other ordered pair of components unreachable."""
    reachable = {node: nx.descendants(graph, node) for node in graph.nodes}
    count = 0
    for removed in graph.nodes:
        reduced = graph.subgraph(node for node in graph.nodes if node != removed)
        for source in reduced.nodes:
            if reachable[source] - {removed} - nx.descendants(reduced, source):
                count += 1
                break
    return count


def _redundant_paths(graph: nx.DiGraph, config: HeuristicsConfig) -> float:
    """Node-disjoint directed paths: designated pair if configured, else mean over reachable pairs."""
    auxiliary = build_auxiliary_node_connectivity(graph)
    residual = build_residual_network(auxiliary, "capacity")

    def disjoint_paths(source: str, target: str) -> int:
        return local_node_connectivity(graph, source, target, auxiliary=auxiliary, residual=residual)

    source, target = config.redundant_paths_source, config.redundant_paths_target
    if source is not None and target is not None:
        if source not in graph or target not in graph or source == target:
            return NAN
        return disjoint_paths(source, target)

    return _mean(
        disjoint_paths(s, t) for s in sorted(graph.nodes) for t in sorted(nx.descendants(graph, s))
    )


def _smell_metrics(
    graph: nx.DiGraph,
    info: ComponentInterfaces,
    module_of: Mapping[str, str],
    config: HeuristicsConfig,
) -> dict[str, float]:
    n = graph.number_of_nodes()
    if n == 0:
        return {
            key: NAN
            for key in (
                "hub_components",
                "god_components",
                "orphan_components",
                "dead_end_components",
                "excessive_fan_out",
                "excessive_fan_in",
                "dense_clusters",
                "dense_cluster_ratio",
            )
        }

    components = list(info.components)
    degree = [graph.degree[c] for c in components]
    fan_in = [graph.in_degree[c] for c in components]
    fan_out = [graph.out_degree[c] for c in components]
    provided = [len(info.provided[c]) for c in components]

    hub_threshold = _threshold(degree, config.hub_degree_threshold, config)
    god_degree = _threshold(degree, config.god_degree_threshold, config)
    god_provided = _threshold(provided, config.god_provided_interfaces_threshold, config)

    undirected = _undirected(graph)
    candidates = [
        members for members in _groups(module_of).values() if len(members) >= config.dense_cluster_min_size
    ]
    dense = sum(nx.density(undirected.subgraph(members)) > config.dense_cluster_density_threshold for members in candidates)

    return {
        "hub_components": _count_above(degree, hub_threshold),
        "god_components": sum(d > god_degree and p > god_provided for d, p in zip(degree, provided)),
        "orphan_components": sum(i == 0 and o == 0 for i, o in zip(fan_in, fan_out)),
        "dead_end_components": sum(o == 0 for o in fan_out),
        "excessive_fan_out": _count_above(fan_out, _threshold(fan_out, config.excessive_fan_out_threshold, config)),
        "excessive_fan_in": _count_above(fan_in, _threshold(fan_in, config.excessive_fan_in_threshold, config)),
        "dense_clusters": dense,
        "dense_cluster_ratio": _ratio(dense, len(candidates)),
    }


def _maintainability_metrics(graph: nx.DiGraph) -> dict[str, float]:
    n = graph.number_of_nodes()
    fan_out = [d for _, d in graph.out_degree]
    # Changes propagate from a provider to the components depending on it (ancestors).
    impact = [len(nx.ancestors(graph, node)) for node in graph.nodes]
    mean_fan_out = _mean(fan_out)
    return {
        "propagation_cost": _ratio(_reachable_pairs(graph), n * (n - 1)),
        "change_impact_mean": _mean(impact),
        "max_change_impact": _max(impact),
        "dependency_concentration": _gini(fan_out),
        "fan_out_cv": _ratio(float(np.std(fan_out)), mean_fan_out) if fan_out else NAN,
    }


def _graph_quality_metrics(graph: nx.DiGraph) -> dict[str, float]:
    n = graph.number_of_nodes()
    if n == 0:
        return {
            key: NAN
            for key in (
                "weakly_connected_components",
                "strongly_connected_components",
                "non_trivial_scc_ratio",
                "clustering_coefficient",
                "assortativity",
                "core_number_mean",
                "core_number_max",
            )
        }

    undirected = _undirected(graph)
    sccs = list(nx.strongly_connected_components(graph))
    cores = list(nx.core_number(undirected).values())
    return {
        "weakly_connected_components": nx.number_weakly_connected_components(graph),
        "strongly_connected_components": len(sccs),
        "non_trivial_scc_ratio": sum(len(scc) for scc in sccs if len(scc) > 1) / n,
        "clustering_coefficient": nx.average_clustering(undirected),
        "assortativity": _assortativity(undirected),
        **_mean_max("core_number", cores),
    }


def _assortativity(undirected: nx.Graph) -> float:
    """Newman's degree assortativity: Pearson correlation of the degrees at both ends of each edge."""
    ends = [(undirected.degree[u], undirected.degree[v]) for u, v in undirected.edges]
    if not ends:
        return NAN
    x = np.array([a for a, b in ends] + [b for a, b in ends], dtype=float)
    y = np.array([b for a, b in ends] + [a for a, b in ends], dtype=float)
    if np.std(x) == 0:
        return NAN
    return float(np.corrcoef(x, y)[0, 1])
