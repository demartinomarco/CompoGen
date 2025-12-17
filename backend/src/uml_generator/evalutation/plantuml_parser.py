from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import List, Tuple

import numpy as np


class NodeType(Enum):
    COMPONENT = "component"
    INTERFACE = "interface"

@dataclass(frozen=True)
class Node:
    name: str
    type: NodeType

class RelationType(Enum):
    IMPLEMENTS = "implements"   # --(
    EXTENDS = "extends"         # --

@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: RelationType

@dataclass(frozen=True)
class Graph:
    adjacency_matrix: List[List[int]]
    component_names: List[str]

@dataclass(frozen=True)
class ComponentDiagram:
    nodes: dict[str, Node]
    edges: List[Edge]

    def print_graph_info(self) -> None:
        """
        Prints information about the graph including components and connections.
        """
        graph = self.to_adjacency_matrix()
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

    def to_adjacency_matrix(self) -> Graph:
        # 1. Extract components
        components = [
            node.name
            for node in self.nodes.values()
            if node.type == NodeType.COMPONENT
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
    nodes: dict[str, Node] = {}
    edges: List[Edge] = []

    def __init__(self, path=None, text=None):
        if text is not None:
            self.content = text
        elif path is not None:
            with open(path, 'r') as f:
                self.content = f.read()
        else:
            raise ValueError("Either 'path' or 'text' must be given.")

        self.index = 0


    def peek_n(self, n: int = 1):
        return self.content[self.index:self.index+n]

    def consume_n(self, n: int = 1):
        old_index = self.index;
        self.index += n
        return self.content[old_index:self.index]

    def parse_relation(self):
        if self.peek_n() == '[':
            from_name = self.parse_component()
        else:
            from_name = self.parse_interface()

        relation_type = self.parse_arrow()

        if self.peek_n() == '[':
            to_name = self.parse_component()
        else:
            to_name = self.parse_interface()

        self.edges.append(Edge(from_name, to_name, relation_type))

        self.consume_whitespace()

    def parse_arrow(self) -> RelationType:
        relation_type: RelationType
        self.consume_whitespace()

        self.expect('-')
        relation_type = RelationType.EXTENDS
        # Apparently, the second dash is optional
        if self.peek_n() == '-':
            self.consume_n()
        if self.peek_n() == '(':
            self.consume_n()
            relation_type = RelationType.IMPLEMENTS

        self.consume_whitespace()
        return relation_type

    def consume_whitespace(self):
        while self.peek_n().isspace():
            self.consume_n()

    def parse_interface(self):
        interface_name = ''
        while self.peek_n().isalnum() or self.peek_n() == '_':
            interface_name += self.consume_n()
        if interface_name == '':
            raise Exception('Interface name cannot be empty.')

        if not interface_name in self.nodes:
            self.nodes[interface_name] = Node(interface_name, NodeType.INTERFACE)

        return interface_name

    def parse_component(self):
        self.consume_n()
        interface_name = ''
        # Interface name can basically contain anything, expect ']'
        while self.peek_n() != ']':
            interface_name += self.consume_n()
        self.expect(']')

        if not interface_name in self.nodes:
            self.nodes[interface_name] = Node(interface_name, NodeType.COMPONENT)

        return interface_name

    def expect(self, expected):
        if self.peek_n(len(expected)) != expected:
            print(self.content[0:self.index])
            raise Exception('Expected char not found')
        self.consume_n(len(expected))

    def parse(self):
        if self.peek_n(9) != '@startuml':
            raise Exception('Missing @startuml at beginning of code')
        self.consume_n(9)

        self.consume_whitespace()

        while self.peek_n() == '[' or self.peek_n().isalnum():
            self.parse_relation()

        self.consume_whitespace()
        if self.peek_n(7) != '@enduml':
            raise Exception('Missing @enduml at end of code')
        self.consume_n(7)
        ComponentDiagram(self.nodes, self.edges).print_graph_info()
        # for now, ignore what comes after @enduml, like methods
        return True


