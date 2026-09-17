from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import List

import numpy as np


class NodeType(Enum):
    """Enumeration of node types in a PlantUML component diagram."""
    COMPONENT = "component"
    INTERFACE = "interface"


@dataclass(frozen=True)
class Node:
    """Represents a node in the UML graph.

    Attributes:
        name: The identifier of the node.
        type: The type of the node (COMPONENT or INTERFACE).
    """
    name: str
    type: NodeType


class RelationType(Enum):
    """Enumeration of relation types between nodes.

    Attributes:
        IMPLEMENTS: Indicates that a component implements an interface.
        EXTENDS: Indicates a general extension relationship.
    """
    IMPLEMENTS = "implements"  # --(
    EXTENDS = "extends"  # --


@dataclass(frozen=True)
class Edge:
    """Represents a directed edge between two nodes.

    Attributes:
        source: The name of the source node.
        target: The name of the target node.
        relation: The type of relation between the nodes.
    """
    source: str
    target: str
    relation: RelationType


@dataclass(frozen=True)
class Graph:
    """Represents the extracted adjacency graph of components.

    Attributes:
        adjacency_matrix: A square matrix representing connectivity between components.
        node_names: A sorted list of component names corresponding to matrix indices.
    """
    adjacency_matrix: List[List[int]]
    component_names: List[str]


@dataclass(frozen=True)
class ComponentDiagram:
    """Represents a parsed PlantUML component diagram.

    Attributes:
        nodes: A mapping from node names to Node objects.
        edges: A list of Edge objects defining relationships.
    """
    nodes: dict[str, Node]
    edges: List[Edge]

    def print_graph_info(self) -> None:
        """Prints information about the graph including components and connections.

        Outputs the total number of components, the list of component names,
        and the adjacency matrix to the console.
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

        Filters for nodes of type COMPONENT and builds an undirected adjacency
        matrix where components are connected if they share a common interface.

        Returns:
            A Graph object containing the adjacency matrix and sorted component names.
        """
        # 1. Extract components
        components = [
            node.name for node in self.nodes.values() if node.type == NodeType.COMPONENT
        ]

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


class Parser:
    """Parser for PlantUML component diagram syntax.

    This parser processes @startuml blocks to extract nodes and edges.

    Attributes:
        nodes: Internal storage for discovered nodes.
        edges: Internal storage for discovered edges.
    """
    nodes: dict[str, Node] = {}
    edges: List[Edge] = []

    def __init__(self, path=None, text=None):
        """Initializes the parser with source content.

        Args:
            path: Path to the .puml file.
            text: PlantUML source code as a string.

        Raises:
            ValueError: If neither path nor text is provided.
        """
        if text is not None:
            self.content = text
        elif path is not None:
            with open(path, "r") as f:
                self.content = f.read()
        else:
            raise ValueError("Either 'path' or 'text' must be given.")

        self.index = 0
        self.nodes = {}
        self.edges = []

    def peek_n(self, n: int = 1):
        """Looks ahead at the next n characters without consuming them.

        Args:
            n: Number of characters to peek.

        Returns:
            The substring of length n starting at the current index.
        """
        return self.content[self.index : self.index + n]

    def consume_n(self, n: int = 1):
        """Consumes n characters from the input stream.

        Args:
            n: Number of characters to consume.

        Returns:
            The substring that was consumed.
        """
        old_index = self.index
        self.index += n
        return self.content[old_index : self.index]

    def parse_relation(self):
        """Parses a single relationship between two nodes.

        Determines whether the source and target are components or interfaces,
        extracts the relation type, and adds the resulting Edge to the edge list.
        """
        if self.peek_n() == "[":
            from_name = self.parse_component()
        else:
            from_name = self.parse_interface()

        relation_type = self.parse_arrow()

        if self.peek_n() == "[":
            to_name = self.parse_component()
        else:
            to_name = self.parse_interface()

        self.edges.append(Edge(from_name, to_name, relation_type))

        self.consume_whitespace()

    def parse_arrow(self) -> RelationType:
        """Parses the arrow symbol to determine the relationship type.

        Returns:
            The detected RelationType (IMPLEMENTS or EXTENDS).
        """
        relation_type: RelationType
        self.consume_whitespace()

        self.expect("-")
        relation_type = RelationType.EXTENDS
        # Apparently, the second dash is optional
        if self.peek_n() == "-":
            self.consume_n()
        if self.peek_n() == "(":
            self.consume_n()
            relation_type = RelationType.IMPLEMENTS

        self.consume_whitespace()
        return relation_type

    def consume_whitespace(self):
        """Consumes all leading whitespace characters from the current position."""
        while self.peek_n().isspace():
            self.consume_n()

    def parse_interface(self):
        """Parses an interface name from the current position.

        Returns:
            The name of the parsed interface.

        Raises:
            Exception: If the interface name is empty.
        """
        interface_name = ""
        while self.peek_n().isalnum() or self.peek_n() == "_":
            interface_name += self.consume_n()
        if interface_name == "":
            raise Exception("Interface name cannot be empty.")

        if interface_name not in self.nodes:
            self.nodes[interface_name] = Node(interface_name, NodeType.INTERFACE)

        return interface_name

    def parse_component(self):
        """Parses a component name enclosed in brackets.

        Returns:
            The name of the parsed component.
        """
        self.consume_n()
        interface_name = ""
        # Interface name can basically contain anything, expect ']'
        while self.peek_n().isalnum() or self.peek_n() == "_":
            interface_name += self.consume_n()
        self.expect("]")

        if interface_name not in self.nodes:
            self.nodes[interface_name] = Node(interface_name, NodeType.COMPONENT)

        return interface_name

    def expect(self, expected):
        """Ensures the next characters match the expected string and consumes them.

        Args:
            expected: The string expected at the current position.

        Raises:
            Exception: If the expected string is not found.
        """
        if self.peek_n(len(expected)) != expected:
            print(self.content[0 : self.index])
            raise Exception("Expected char not found")
        self.consume_n(len(expected))

    def parse(self):
        """Parses the entire PlantUML source code.

        Expects the content to be wrapped in @startuml and @enduml tags.

        Returns:
            A ComponentDiagram object containing all parsed nodes and edges.

        Raises:
            Exception: If @startuml or @enduml tags are missing.
        """
        if self.peek_n(9) != "@startuml":
            raise Exception("Missing @startuml at beginning of code")
        self.consume_n(9)

        self.consume_whitespace()

        while self.peek_n() == "[" or self.peek_n().isalnum():
            self.parse_relation()

        self.consume_whitespace()
        if self.peek_n(7) != "@enduml":
            raise Exception("Missing @enduml at end of code")
        self.consume_n(7)
        # for now, ignore what comes after @enduml, like methods
        return ComponentDiagram(self.nodes, self.edges)
