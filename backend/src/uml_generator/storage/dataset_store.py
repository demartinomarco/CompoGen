from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(frozen=True)
class DatasetReference:
    dataset_name: str
    dataset_item_name: str
    reference_text: str
    reference_diagram: str
    version: int
    tag: str


_DIAGRAM_FILENAME_RE = re.compile(
    r"^component_(\d+)(?:_([^.]+))?\.puml$"
)


def _read_required_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Required dataset file not found: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"Required dataset path is not a file: {path}")
    return path.read_text(encoding="utf-8").strip()


def _parse_diagram_filename(path: Path) -> tuple[int, str]:
    """
    Supported formats:
        component_00.puml
        component_00_base.puml
        component_01_rename.puml
    """
    match = _DIAGRAM_FILENAME_RE.fullmatch(path.name)
    if not match:
        raise ValueError(
            f"Invalid diagram filename format: {path.name}. "
            "Expected format: component_<version>[_<tag>].puml"
        )

    version_str, tag = match.groups()
    return int(version_str), tag or ""


def make_dataset_reference_id(reference: DatasetReference) -> str:
    base = (
        f"{reference.dataset_name}/"
        f"{reference.dataset_item_name}/"
        f"v{reference.version:02d}"
    )
    return f"{base}_{reference.tag}" if reference.tag else base


def load_dataset_store(root_dir: Path) -> dict[str, DatasetReference]:
    """
    Load all references from a directory structured like:

        <root_dir>/
            <dataset_name>/
                <dataset_item_name>/
                    system_specifications.txt
                    diagrams/
                        component_00_base.puml
                        component_00_rename.puml
                        component_01_base.puml
                        ...

    Returns:
        dict[str, DatasetReference]

    The key format is:
        <dataset_name>/<dataset_item_name>/v<version>_<tag>
    """
    if not root_dir.exists():
        raise FileNotFoundError(f"Dataset root does not exist: {root_dir}")

    if not root_dir.is_dir():
        raise NotADirectoryError(f"Dataset root is not a directory: {root_dir}")

    store: dict[str, DatasetReference] = {}

    for dataset_dir in sorted(root_dir.iterdir()):
        if not dataset_dir.is_dir():
            continue

        dataset_name = dataset_dir.name

        for item_dir in sorted(dataset_dir.iterdir()):
            if not item_dir.is_dir():
                continue

            dataset_item_name = item_dir.name
            reference_text_path = item_dir / "system_specifications.txt"
            diagrams_dir = item_dir / "diagrams"

            if not reference_text_path.exists() or not diagrams_dir.is_dir():
                continue

            reference_text = _read_required_file(reference_text_path)

            for diagram_path in sorted(diagrams_dir.glob("component_*.puml")):
                version, tag = _parse_diagram_filename(diagram_path)

                reference = DatasetReference(
                    dataset_name=dataset_name,
                    dataset_item_name=dataset_item_name,
                    reference_text=reference_text,
                    reference_diagram=_read_required_file(diagram_path),
                    version=version,
                    tag=tag,
                )

                reference_id = make_dataset_reference_id(reference)

                if reference_id in store:
                    raise ValueError(f"Duplicate dataset reference detected: {reference_id}")

                store[reference_id] = reference

    return store