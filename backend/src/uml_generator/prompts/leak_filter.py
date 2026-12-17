"""Leak filter for prompt examples (PLAN §1.4, §2.4, M1.6).

``exclude_item_ids = {source_item_id} ∪ near_duplicates(spec) ∪ client exclusions``.

Near-duplicates are dataset items whose specification contains most of the input's word 3-grams
(shingle containment ≥ ``NEAR_DUPLICATE_THRESHOLD``). This catches a dataset specification pasted as
free text without a ``source_item_id``, also after light edits.

Threshold choice (measured on the 17 dataset specifications): distinct dataset items share at most
5.4% of their 3-grams; a specification with 10% of its words replaced keeps 65–77%, and its first half
alone keeps 63–78%. ``τ = 0.3`` sits far from both. Inputs with fewer than ``MIN_SHINGLES`` 3-grams
(a sentence or two) are never flagged, so short unrelated prompts sharing a stock phrase are not.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from uml_generator.prompts.text_index import shingle_containment, shingles

NEAR_DUPLICATE_THRESHOLD = 0.3
MIN_SHINGLES = 8


@dataclass(frozen=True)
class Exclusions:
    """The leak-filter result.

    Attributes:
        item_ids: All excluded item ids (source item first, then near-duplicates, then client ids).
        near_duplicates: Near-duplicate item ids with their containment score.
    """

    item_ids: tuple[str, ...]
    near_duplicates: dict[str, float] = field(default_factory=dict)

    def as_set(self) -> frozenset[str]:
        return frozenset(self.item_ids)


@lru_cache(maxsize=8)
def _corpus_shingles(signature: tuple[tuple[str, str], ...]) -> tuple[tuple[str, frozenset], ...]:
    return tuple((item_id, frozenset(shingles(text))) for item_id, text in signature)


def _store_signature(dataset_store: Mapping[str, Any] | None) -> tuple[tuple[str, str], ...]:
    if dataset_store is None:
        from uml_generator.storage.dataset_store import get_dataset_store

        dataset_store = get_dataset_store()
    return tuple(
        sorted((item.make_item_id(), item.specification_text) for item in dataset_store.values())
    )


def near_duplicates(
    specification: str,
    *,
    threshold: float = NEAR_DUPLICATE_THRESHOLD,
    dataset_store: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Dataset items whose specification is a near-duplicate of ``specification``.

    Returns:
        ``{item_id: containment}`` for every item at or above ``threshold``, best first.
    """
    query = shingles(specification)
    if len(query) < MIN_SHINGLES:
        return {}
    hits = [
        (item_id, shingle_containment(query, doc))
        for item_id, doc in _corpus_shingles(_store_signature(dataset_store))
    ]
    hits = [(item_id, score) for item_id, score in hits if score >= threshold]
    hits.sort(key=lambda pair: (-pair[1], pair[0]))
    return {item_id: round(score, 4) for item_id, score in hits}


def compute_exclusions(
    specification: str,
    *,
    source_item_id: str | None = None,
    extra: Iterable[str] = (),
    threshold: float = NEAR_DUPLICATE_THRESHOLD,
    dataset_store: Mapping[str, Any] | None = None,
) -> Exclusions:
    """``{source_item_id} ∪ near_duplicates(specification) ∪ extra``, in that order, without repeats."""
    duplicates = near_duplicates(specification, threshold=threshold, dataset_store=dataset_store)
    ordered = [*([source_item_id] if source_item_id else []), *duplicates, *extra]
    return Exclusions(item_ids=tuple(dict.fromkeys(ordered)), near_duplicates=duplicates)
