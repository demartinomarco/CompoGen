"""Dataset items whose specification and expert diagram are hardcoded in the LLM judge prompt.

The judge always shows the three ICSA few-shot examples (``resources/prompt/evaluation/data.jsonl``). Whoever
generates for one of those items must not use the judge (its prompt would contain the expected answer).
The set is derived at runtime by matching each few-shot diagram (reference_guard.matches) against the dataset store.
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def judge_few_shot_item_ids() -> frozenset[str]:
    """Canonical ``<dataset>_<item>`` ids of the judge few-shot items. Raises if the few-shots or the
    dataset store cannot be read (callers fail closed)."""
    from uml_generator.domains.reference_guard import matches
    from uml_generator.inference.llm_evaluator import LLMEvaluator
    from uml_generator.storage.dataset_store import get_dataset_store

    shots = LLMEvaluator._load_hardcoded_few_shots()
    if not shots:
        raise RuntimeError("judge few-shots unavailable")
    store = get_dataset_store()
    ids: set[str] = set()
    for shot in shots:
        diagram = shot.get("reference") or ""
        for item in store.values():
            # the few-shot diagrams are lightly reformatted copies of the dataset ones: fuzzy match
            if diagram and any(matches(diagram, d.content) for d in item.diagrams):
                ids.add(item.make_item_id())
    return frozenset(ids)
