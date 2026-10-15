"""Provides graph representation and conversion for PlantUML component diagrams."""

from dataclasses import dataclass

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
    edges: list[Edge]

    def print_graph_info(self) -> None:
        """
        Prints information about the graph including components and connections.
        """
        graph = self.to_graph()
        matrix = graph.adjacency_matrix
        node_names = graph.node_names

        print("Component Graph Information")
        print("=" * 40)
        print(f"Total Components: {len(node_names)}")
        print(f"Components: {', '.join(node_names)}")
        print("\nAdjacency Matrix:")
        print("    " + " ".join([f"{name[:3]:>3}" for name in node_names]))
        for i, name in enumerate(node_names):
            row = " ".join([f"{val:>3}" for val in matrix[i]])
            print(f"{name[:3]:3} {row}")

        # Calculate statistics
        total_connections = np.sum(matrix) // 2  # Divide by 2 for undirected
        print(f"\nTotal Connections: {total_connections}")

    def to_graph(self) -> Graph:
        # Include both components and interfaces as graph nodes.
        """Converts the component diagram into a Graph object.

        Returns:
            Graph: A Graph object containing the adjacency matrix and node names.
        """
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
