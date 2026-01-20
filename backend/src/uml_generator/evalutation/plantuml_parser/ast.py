from dataclasses import dataclass
from enum import Enum


class NodeType(Enum):
    COMPONENT = "component"
    INTERFACE = "interface"


@dataclass(frozen=True)
class Node:
    name: str
    type: NodeType


class RelationType(Enum):
    IMPLEMENTS = "implements"  # --(
    EXTENDS = "extends"  # --


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: RelationType
