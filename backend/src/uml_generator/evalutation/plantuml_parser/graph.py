"""Provides graph representation and conversion for PlantUML component diagrams."""

from dataclasses import dataclass
from typing import List

import numpy as np
from uml_generator.evalutation.plantuml_parser import Edge, Node
from uml_generator.evalutation.plantuml_parser.ast import RelationType


@dataclass(frozen=True)
class Graph:
    """A representation of a graph using an adjacency matrix.

    Attributes:
        adjacency_matrix (list[list[int]]): A square matrix representing connections between nodes.
        node_names (list[str]): The names of the nodes in the graph, ordered by index.
    """
    adjacency_matrix: list[list[int]]
    node_names: list[str]


@dataclass(frozen=True)
class ComponentDiagram:
    """A diagram composed of nodes and edges, capable of being converted to a graph.

    Attributes:
        nodes (dict[str, Node]): A mapping from node names to Node objects.
        edges (list[Edge]): A list of Edge objects representing connections.
    """
    nodes: dict[str, Node]
    edges: List[Edge]

    def print_graph_info(self) -> None:
        """Prints information about the graph including components and connections.

        Returns:
            None
        """
        graph = self.to_graph()
        matrix = graph.adjacency_matrix
        component_names = graph.component_names

        print("Component Graph Information")
        print("=" * 40)
        print(f"Total Components: {len(component_names)}")
        print(f"Components: {', '.join(component_names)}")
        print("\nAdjacency Matrix:")
        print("    " + " ".join([f"{name[:3]:>3}" for name in component_names]))
        for i, name in enumerate(component_names):
            row = " ".join([f"{val:>3}" for val in matrix[i]])
            print(f"{name[:3]:3} {row}")

        # Calculate statistics
        total_connections = np.sum(matrix) // 2  # Divide by 2 for undirected
        print(f"\nTotal Connections: {total_connections}")

    def to_graph(self) -> Graph:
        """Converts the component diagram into a Graph object.

        Returns:
            Graph: A Graph object containing the adjacency matrix and node names.
        """
        # Include both components and interfaces as graph nodes.
        graph_nodes = sorted(
            self.nodes.values(),
            key=lambda node: (node.name, node.type.value),
        )

        components.sort()  # deterministic ordering
        index = {name: i for i, name in enumerate(components)}

        n = len(components)
        matrix = [[0] * n for _ in range(n)]

        # 2. Build interface → connected components map
        interface_to_components = defaultdict(set)

        for edge in self.edges:
            src = self.nodes.get(edge.source)
            tgt = self.nodes.get(edge.target)

            if not src or not tgt:
                continue

            if src.type == NodeType.INTERFACE and tgt.type == NodeType.COMPONENT:
                interface_to_components[src.name].add(tgt.name)
            elif src.type == NodeType.COMPONENT and tgt.type == NodeType.INTERFACE:
                interface_to_components[tgt.name].add(src.name)

        # 3. For each interface, connect all component pairs
        for comps in interface_to_components.values():
            comps = list(comps)
            for i in range(len(comps)):
                for j in range(i + 1, len(comps)):
                    a, b = comps[i], comps[j]
                    ia, ib = index[a], index[b]
                    matrix[ia][ib] = 1
                    matrix[ib][ia] = 1  # undirected

        return Graph(matrix, components)
