from __future__ import annotations

"""Model and dataset listings of the API. The model catalog itself lives in
``uml_generator.domains.capabilities`` (one source of truth); these are dict views of it."""

from pathlib import Path
from typing import Any, TypedDict

from uml_generator.domains import capabilities
from uml_generator.domains.capabilities import ModelCapabilities, get_catalog
from uml_generator.storage.dataset_store import DatasetStore


class DatasetItemSummary(TypedDict):
    """A summary of a dataset item.

    Attributes:
        id: The unique identifier of the dataset item.
        group: The name of the dataset.
        name: The name of the item.
        specification: The specification text of the item.
        reference_diagram: The content of the first reference diagram, if available.
        diagram_count: The total number of diagrams associated with the item.
    """
    id: str
    group: str
    name: str
    specification: str
    reference_diagram: str
    diagram_count: int


def _as_dicts(models: list[ModelCapabilities]) -> list[dict[str, Any]]:
    return [model.model_dump(mode="json") for model in models]


def load_model_catalog(path: Path | None = None) -> list[dict[str, Any]]:
    """Every model of the catalog, generation and embedding models alike.

    Without ``path`` this is the dynamic catalog (endpoint discovery + overlay,
    ``uml_generator.domains.capabilities.get_catalog``). With ``path`` it is the static view of that
    overlay file (no discovery).
    """
    catalog = get_catalog() if path is None else capabilities.load_model_catalog(path)
    return _as_dicts(catalog.models)


def load_available_models(path: Path | None = None) -> list[dict[str, Any]]:
    """The generation models of the catalog (embedding models are left out). See ``load_model_catalog``."""
    return [model for model in load_model_catalog(path) if not model["embedding"]]


def load_embedding_models(path: Path | None = None) -> list[dict[str, Any]]:
    """The embedding models of the catalog. See ``load_model_catalog``."""
    return [model for model in load_model_catalog(path) if model["embedding"]]


def dataset_item_summaries(dataset_store: DatasetStore) -> list[DatasetItemSummary]:
    """Generates summaries for all items in the dataset store.

    Args:
        dataset_store: The store containing dataset items.

    Returns:
        A list of DatasetItemSummary dictionaries, sorted by item ID.
    """
    return [
        {
            "id": item_id,
            "group": item.dataset_name,
            "name": item.item_name,
            "specification": item.specification_text,
            "reference_diagram": item.diagrams[0].content if item.diagrams else "",
            "diagram_count": len(item.diagrams),
        }
        for item_id, item in sorted(dataset_store.items())
    ]
