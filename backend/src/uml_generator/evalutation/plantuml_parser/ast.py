from dataclasses import dataclass
from enum import Enum

"""Abstract Syntax Tree (AST) definitions for the PlantUML parser."""


class NodeType(Enum):
    """Supported node types in the PlantUML AST."""
    COMPONENT = "component"
    INTERFACE = "interface"


@dataclass(frozen=True)
class Node:
    """Represents a node (component or interface) in the PlantUML diagram.

    Attributes:
        name (str): The name of the node.
        type (NodeType): The type of the node.
    """
    name: str
    type: NodeType


class RelationType(Enum):
    """Supported relation types between nodes in the PlantUML AST."""
    IMPLEMENTS = "implements"  # --(
    EXTENDS = "extends"  # --


@dataclass(frozen=True)
class Edge:
    """Represents a relation (edge) between two nodes in the PlantUML diagram.

    Attributes:
        source (str): The name of the source node.
        target (str): The name of the target node.
        relation (RelationType): The type of relation between the source and target.
    """
    source: str
    target: str
    relation: RelationType
