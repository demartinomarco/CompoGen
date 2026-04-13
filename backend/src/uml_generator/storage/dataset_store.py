from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DatasetReference:
    dataset_id: str
    reference_text: str
    reference_diagram: str


def _read_required_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Required dataset file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def load_dataset_store(dataset_root: Path, dataset_prefix: str | None = None) -> dict[str, DatasetReference]:
    if not dataset_root.exists():
        raise FileNotFoundError(f"Dataset root does not exist: {dataset_root}")

    if not dataset_root.is_dir():
        raise NotADirectoryError(f"Dataset root is not a directory: {dataset_root}")

    prefix = dataset_prefix or dataset_root.name
    store: dict[str, DatasetReference] = {}

    for item_dir in sorted(dataset_root.iterdir()):
        if not item_dir.is_dir():
            continue

        reference_diagram_path = item_dir / "component_diagram.txt"
        reference_text_path = item_dir / "system_specifications.txt"

        if not reference_diagram_path.exists() or not reference_text_path.exists():
             continue

        dataset_id = f"{prefix}_{item_dir.name}"

        if dataset_id in store:
            raise ValueError(f"Duplicate dataset id detected: {dataset_id}")

        store[dataset_id] = DatasetReference(
            dataset_id=dataset_id,
            reference_text=_read_required_file(reference_text_path),
            reference_diagram=_read_required_file(reference_diagram_path),
        )

    return store