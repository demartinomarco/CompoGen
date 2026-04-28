from dataclasses import dataclass

import numpy as np

from uml_generator.evalutation.plantuml_parser import Edge, Node
from uml_generator.evalutation.plantuml_parser.ast import RelationType


@dataclass(frozen=True)
class Graph:
    adjacency_matrix: list[list[int]]
    component_names: list[str]


@dataclass(frozen=True)
class ComponentDiagram:
    nodes: dict[str, Node]
    edges: list[Edge]

    def print_graph_info(self) -> None:
        """
        Prints information about the graph including components and connections.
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
        # Include both components and interfaces as graph nodes.
        graph_nodes = sorted(
            self.nodes.values(),
            key=lambda node: (node.name, node.type.value),
        )

        node_names = [node.name for node in graph_nodes]
        index = {node.name: i for i, node in enumerate(graph_nodes)}

        n = len(graph_nodes)
        matrix = [[0] * n for _ in range(n)]

        for edge in self.edges:
            if edge.source not in index or edge.target not in index:
                continue

            if edge.relation == RelationType.EXTENDS:
                # "--" direction: source -> target
                source = edge.source
                target = edge.target
            elif edge.relation == RelationType.IMPLEMENTS:
                # "--(" direction: target -> source
                source = edge.target
                target = edge.source
            else:
                continue

            matrix[index[source]][index[target]] = 1

        return Graph(matrix, node_names)
