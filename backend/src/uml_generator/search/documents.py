"""Index documents built from the dataset store.

Two document kinds (one index each):

- ``specs``: one document per dataset item (``id`` = item id ``<dataset>_<item>``).
- ``diagrams``: one document per **base** diagram (``id`` = ``<item_id>/<diagram_id>``). The other tags
  (``rename``, ``shuffle``, ``details``, ...) are calibration perturbations and are never indexed.

Every document has ``source = "dataset"``; ``"user"`` is reserved for users' saved diagrams (future).
Embeddings and derived data (sentence windows, node-name embeddings) are added by the indexer.
"""
from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import NodeType, Parser, ParserError
from uml_generator.search.text import split_identifier
from uml_generator.search.titles import derive_title
from uml_generator.storage.dataset_store import DatasetItem

SOURCE_DATASET = "dataset"
SOURCE_USER = "user"  # reserved: users' saved diagrams (FUTURE_IDEAS §5)
BASE_TAG = "base"


class DocKind(str, Enum):
    SPECS = "specs"
    DIAGRAMS = "diagrams"


@dataclass(frozen=True)
class ParsedDiagram:
    components: list[str]
    interfaces: list[str]
    node_names: list[str]
    node_types: list[str]
    adjacency: list[list[int]]

    @property
    def graph_json(self) -> dict[str, Any]:
        return {"node_names": self.node_names, "node_types": self.node_types, "adjacency": self.adjacency}


def parse_diagram(puml: str) -> ParsedDiagram:
    """Parses a PlantUML component diagram (raises ``ParserError`` if it is malformed)."""
    diagram = Parser(text=PlantUMLExtractor.extract(puml)).parse()
    graph = diagram.to_graph()
    types = {name: node.type for name, node in diagram.nodes.items()}
    components = sorted(n for n, t in types.items() if t == NodeType.COMPONENT)
    interfaces = sorted(n for n, t in types.items() if t == NodeType.INTERFACE)
    return ParsedDiagram(
        components=components,
        interfaces=interfaces,
        node_names=list(graph.node_names),
        node_types=[types[n].value for n in graph.node_names],
        adjacency=[list(row) for row in graph.adjacency_matrix],
    )


def try_parse_diagram(puml: str) -> ParsedDiagram | None:
    try:
        return parse_diagram(puml)
    except (ParserError, ValueError, IndexError):
        return None


def diagram_text_repr(components: Iterable[str], interfaces: Iterable[str]) -> str:
    """Lexical representation of a diagram: the element names split into words."""
    return (
        "Components: " + "; ".join(split_identifier(c) for c in components) + ". "
        "Interfaces: " + "; ".join(split_identifier(i) for i in interfaces) + "."
    )


def load_overview(path: Path) -> dict[tuple[str, str, str], dict[str, str]]:
    """``overview.csv`` rows keyed by (dataset, item, component id ``NN``)."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        return {
            (row["source_dataset"], row["sample_id"], row["component_id"]): row for row in csv.DictReader(handle)
        }


def build_documents(
    items: Iterable[DatasetItem],
    overview: dict[tuple[str, str, str], dict[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Spec and base-diagram documents (without embeddings) of the given dataset items."""
    overview = overview or {}
    specs: list[dict[str, Any]] = []
    diagrams: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda i: i.make_item_id()):
        item_id = item.make_item_id()
        title = derive_title(item.specification_text, item.dataset_name, item.item_name)
        base = sorted((d for d in item.diagrams if d.tag == BASE_TAG), key=lambda d: d.version)
        diagram_ids = [d.make_diagram_id() for d in base]
        domain = None
        for diagram in base:
            row = overview.get((item.dataset_name, item.item_name, f"{diagram.version:02d}"), {})
            domain = domain or row.get("application_domain") or None
            parsed = parse_diagram(diagram.content)
            diagram_id = diagram.make_diagram_id()
            diagrams.append(
                {
                    "id": f"{item_id}/{diagram_id}",
                    "item_id": item_id,
                    "diagram_id": diagram_id,
                    "dataset": item.dataset_name,
                    "item": item.item_name,
                    "index": diagram.version,
                    "tag": diagram.tag,
                    "source": SOURCE_DATASET,
                    "title": title,
                    "architectural_style": row.get("architectural_style") or None,
                    "alternatives": diagram_ids,
                    "puml": diagram.content,
                    "components": parsed.components,
                    "interfaces": parsed.interfaces,
                    "text_repr": diagram_text_repr(parsed.components, parsed.interfaces),
                    "graph": parsed.graph_json,
                }
            )
        specs.append(
            {
                "id": item_id,
                "item_id": item_id,
                "dataset": item.dataset_name,
                "item": item.item_name,
                "source": SOURCE_DATASET,
                "title": title,
                "domain": domain,
                "text": item.specification_text,
                "alternatives": diagram_ids,
            }
        )
    return specs, diagrams
