"""Seed ``datasets`` / ``dataset_items`` / ``diagrams`` from ``resources/data`` (all diagram tags).

Idempotent: rows are upserted by natural id, so re-running after a dataset change updates the tables.
Diagram metadata (architectural style, origin, rationale) comes from ``resources/data/overview.csv``.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from uml_generator.gateway.models import Dataset, DatasetItemRow, DiagramRow
from uml_generator.storage.dataset_store import _load_dataset_store


@dataclass(frozen=True)
class SeedResult:
    datasets: int
    items: int
    diagrams: int


def _overview(root: Path) -> dict[tuple[str, str, int], dict[str, str]]:
    path = root / "overview.csv"
    if not path.is_file():
        return {}
    rows: dict[tuple[str, str, int], dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                key = (row["source_dataset"], row["sample_id"], int(row["component_id"]))
            except (KeyError, ValueError):
                continue
            rows[key] = {k: v for k, v in row.items()
                         if k not in ("source_dataset", "sample_id", "component_id") and v}
    return rows


def seed_datasets(db: Session, root: Path | str = Path("resources/data")) -> SeedResult:
    root = Path(root)
    store = _load_dataset_store(root)
    overview = _overview(root)
    datasets: set[str] = set()
    n_diagrams = 0
    for item in store.values():
        if item.dataset_name not in datasets:
            datasets.add(item.dataset_name)
            if db.get(Dataset, item.dataset_name) is None:
                db.add(Dataset(name=item.dataset_name))
                db.flush()
        item_id = item.make_item_id()
        row = db.get(DatasetItemRow, item_id)
        domain = next((m.get("application_domain") for (d, s, _), m in overview.items()
                       if d == item.dataset_name and s == item.item_name and m.get("application_domain")), None)
        meta = {"application_domain": domain} if domain else {}
        if row is None:
            row = DatasetItemRow(id=item_id, dataset=item.dataset_name, name=item.item_name,
                                 specification=item.specification_text, meta=meta)
            db.add(row)
        else:
            row.specification = item.specification_text
            row.meta = meta
        db.flush()
        existing = {d.diagram_id: d for d in db.scalars(select(DiagramRow).where(DiagramRow.item_id == item_id))}
        for diagram in item.diagrams:
            diagram_id = diagram.make_diagram_id()
            diagram_meta = overview.get((item.dataset_name, item.item_name, diagram.version), {})
            diagram_meta = {k: v for k, v in diagram_meta.items() if k != "application_domain"}
            current = existing.pop(diagram_id, None)
            if current is None:
                db.add(DiagramRow(item_id=item_id, diagram_id=diagram_id, version=diagram.version,
                                  tag=diagram.tag or "", content=diagram.content, meta=diagram_meta))
            else:
                current.content = diagram.content
                current.meta = diagram_meta
            n_diagrams += 1
        for stale in existing.values():
            db.delete(stale)
    db.flush()
    return SeedResult(datasets=len(datasets), items=len(store), diagrams=n_diagrams)
