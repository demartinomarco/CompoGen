from __future__ import annotations

"""Dataset store module for managing UML diagram datasets.

This module provides functionality to load, store, and retrieve dataset items
consisting of system specifications and associated UML diagram references
from the filesystem.
"""

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DiagramReference:
    """Reference to a specific version of a UML diagram.

    Attributes:
        content: The raw text content of the PUML file.
        version: The version number of the diagram.
        tag: An optional tag identifying a specific variant of the version.
    """
    content: str
    version: int
    tag: str = ""

    def make_diagram_id(self) -> str:
        """Generates a unique identifier for the diagram based on version and tag.

        Returns:
            A string identifier in the format 'v{version}_{tag}' or 'v{version}'.
        """
        return f"v{self.version}_{self.tag}" if self.tag else f"v{self.version}"


@dataclass(frozen=True)
class DatasetItem:
    """An item within a dataset containing specifications and diagrams.

    Attributes:
        dataset_name: The name of the dataset this item belongs to.
        item_name: The name of the specific item within the dataset.
        specification_text: The content of the system specification file.
        diagrams: A list of diagram references associated with this item.
    """
    dataset_name: str
    item_name: str
    specification_text: str
    diagrams: list[DiagramReference]

    def make_item_id(self) -> str:
        """Generates a unique identifier for the dataset item.

        Returns:
            A string identifier in the format '{dataset_name}_{item_name}'.
        """
        return f"{self.dataset_name}_{self.item_name}"


DatasetStore = dict[str, DatasetItem]

_DIAGRAM_FILENAME_RE = re.compile(r"^component_(\d+)(?:_([^.]+))?\.puml$")

_DATASET_STORE: DatasetStore | None = None
DATASET_ROOT = Path("./resources/data/")


def _read_required_file(path: Path) -> str:
    """Reads and strips content from a required file.

    Args:
        path: Path to the file to read.

    Returns:
        The stripped text content of the file.

    Raises:
        FileNotFoundError: If the path does not exist or is not a file.
    """
    if not path.exists():
        raise FileNotFoundError(f"Required dataset file not found: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"Required dataset path is not a file: {path}")
    return path.read_text(encoding="utf-8").strip()


def _parse_diagram_filename(path: Path) -> tuple[int, str]:
    """Parses a diagram filename to extract version and tag.

    Args:
        path: Path to the PUML file.

    Returns:
        A tuple containing the version (int) and the tag (str).

    Raises:
        ValueError: If the filename does not match the expected format.
    """
    match = _DIAGRAM_FILENAME_RE.fullmatch(path.name)
    if not match:
        raise ValueError(
            f"Invalid diagram filename format: {path.name}. "
            "Expected format: component_<version>[_<tag>].puml"
        )

    version_str, tag = match.groups()
    return int(version_str), tag or ""


def _load_dataset_store(root_dir: Path) -> DatasetStore:
    """Loads the dataset store from the specified root directory.

    Args:
        root_dir: The root directory containing dataset folders.

    Returns:
        A dictionary mapping item IDs to DatasetItem objects.

    Raises:
        FileNotFoundError: If the root directory does not exist.
        NotADirectoryError: If the root path is not a directory.
        ValueError: If duplicate diagrams or dataset items are detected.
    """
    if not root_dir.exists():
        raise FileNotFoundError(f"Dataset root does not exist: {root_dir}")

    if not root_dir.is_dir():
        raise NotADirectoryError(f"Dataset root is not a directory: {root_dir}")

    store: DatasetStore = {}

    for dataset_dir in sorted(root_dir.iterdir()):
        if not dataset_dir.is_dir():
            continue

        dataset_name = dataset_dir.name

        for item_dir in sorted(dataset_dir.iterdir()):
            if not item_dir.is_dir():
                continue

            item_name = item_dir.name
            item_id = f"{dataset_name}/{item_name}"

            specification_path = item_dir / "system_specifications.txt"
            diagrams_dir = item_dir / "diagrams"

            if not specification_path.exists() or not diagrams_dir.is_dir():
                continue

            specification_text = _read_required_file(specification_path)

            diagrams: list[DiagramReference] = []
            seen: set[tuple[int, str]] = set()

            for diagram_path in sorted(diagrams_dir.glob("component_*.puml")):
                version, tag = _parse_diagram_filename(diagram_path)
                key = (version, tag)

                if key in seen:
                    raise ValueError(
                        f"Duplicate diagram detected in {item_id}: "
                        f"version={version}, tag={tag!r}"
                    )

                seen.add(key)
                diagrams.append(
                    DiagramReference(
                        content=_read_required_file(diagram_path),
                        version=version,
                        tag=tag,
                    )
                )

            if diagrams:
                if item_id in store:
                    raise ValueError(f"Duplicate dataset item detected: {item_id}")

                store[item_id] = DatasetItem(
                    dataset_name=dataset_name,
                    item_name=item_name,
                    specification_text=specification_text,
                    diagrams=diagrams,
                )

    return store


def get_dataset_store() -> DatasetStore:
    """Retrieves the global dataset store, loading it if necessary.

    Returns:
        The initialized DatasetStore.
    """
    global _DATASET_STORE
    if _DATASET_STORE is None:
        _DATASET_STORE = _load_dataset_store(DATASET_ROOT)
    return _DATASET_STORE


def get_dataset_item(item_id: str) -> DatasetItem:
    """Retrieves a specific dataset item by its ID.

    Args:
        item_id: The unique identifier of the dataset item.

    Returns:
        The requested DatasetItem.
    """
    return get_dataset_store()[item_id]


def get_dataset_items_ids() -> list[str]:
    """Retrieves a list of all available dataset item IDs.

    Returns:
        A list of strings containing the IDs of all items in the store.
    """
    return list(get_dataset_store().keys())
