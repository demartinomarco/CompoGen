from dataclasses import dataclass
from enum import Enum
from typing import List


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

        # for now, ignore what comes after @enduml, like methods
        return True


