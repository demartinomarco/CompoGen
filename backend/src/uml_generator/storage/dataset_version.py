"""Dataset version: a deterministic hash of the dataset content that calibrations and search indices depend on.

The version covers, for every dataset item (sorted by item id):

- the specification text;
- every diagram (base diagrams and calibration variants such as ``rename``/``shuffle``/``details``) as
  ``(version, tag, content)``.

The calibration pairs and their labels are not stored data: the presets build them from the diagram roles
(``version`` + ``tag``, e.g. ``base_0`` vs ``rename_1``) of the items above, so the hash covers them through
the roles. ``CALIBRATION_PAIRS_RULES`` is part of the hash and must be bumped when the pair/label
construction in ``presets/evaluation/*_calibration.py`` changes (the code itself is tracked by the code
version of each calibration).

Format: ``ds<FORMAT>-<sha256[:16]>``. Used by the calibration registry (``domains/contracts/evaluation.py``,
stale-calibration check) and the search indexer (index fingerprint).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections.abc import Iterable
from pathlib import Path

from uml_generator.storage.dataset_store import DatasetItem

logger = logging.getLogger(__name__)

DATASET_VERSION_FORMAT = 1
CALIBRATION_PAIRS_RULES = 1
"""Version of the calibration pair/label rules (role-based, ICSA presets). Bump when they change."""


def dataset_version(items: Iterable[DatasetItem]) -> str:
    """The dataset version of ``items`` (order-independent)."""
    payload = {
        "format": DATASET_VERSION_FORMAT,
        "calibration_pairs_rules": CALIBRATION_PAIRS_RULES,
        "items": sorted(
            [
                item.make_item_id(),
                item.specification_text,
                sorted([d.version, d.tag, d.content] for d in item.diagrams),
            ]
            for item in items
        ),
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return f"ds{DATASET_VERSION_FORMAT}-{hashlib.sha256(blob).hexdigest()[:16]}"


def dataset_version_of_root(data_root: Path) -> str:
    """The dataset version of the dataset stored under ``data_root``."""
    from uml_generator.storage import dataset_store

    return dataset_version(dataset_store._load_dataset_store(Path(data_root)).values())


_current: str | None = None
_current_loaded = False
_lock = threading.Lock()


def current_dataset_version() -> str | None:
    """The version of the dataset in ``resources/data`` (cached), or None when it cannot be read."""
    global _current, _current_loaded
    with _lock:
        if not _current_loaded:
            try:
                from uml_generator.storage.dataset_store import get_dataset_store

                _current = dataset_version(get_dataset_store().values())
            except Exception as exc:  # e.g. not run from backend/: version unknown, never "stale"
                logger.warning("Dataset version unavailable (%s).", type(exc).__name__)
                _current = None
            _current_loaded = True
        return _current
