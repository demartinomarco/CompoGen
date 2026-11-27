"""Guard on the user-provided agent reference diagram (PLAN M4, owner decision: no leaks).

The agent may compare its candidates against a reference diagram the user attached to the request
(``agentic.reference_diagram``). That reference must not be (a near-copy of) a diagram of an **excluded**
item (the source item, its leak-filter near-duplicates, client exclusions): otherwise the agent would score
its candidates against the expert answer. Every stored variant of an excluded item is checked (base,
rename, shuffle, shuffle_rename, details), since the variants are near-copies too.

Two checks, either one is a match:

1. **Text.** Lowercase, drop markdown fences, ``@startuml`` / ``@enduml``, comments and all whitespace,
   then compare the sets of lines and of token 3-grams by containment (both directions; the smaller side
   must have at least ``MIN_LINES`` lines / ``MIN_TRIGRAMS`` 3-grams). Match at ``TEXT_THRESHOLD``.
2. **Structure.** Parse both diagrams with the project PlantUML parser, normalise names (lowercase, drop the
   ``_I`` interface suffix, keep only alphanumerics) and compare the relation triples
   ``(source, relation, target)`` by Jaccard. Match at ``STRUCTURE_THRESHOLD``. When the reference cannot
   be parsed only the text check applies.

Thresholds (measured on the bundled datasets, ``tests/m4_reference_guard_test.py``): the largest
similarity between diagrams of **different** items (109 diagrams, all variants, all pairs) is 0.48 for the text
check (two exam editions of the same course share interface lines) and
0.125 for the structural check; the thresholds are set well above (0.75 and 0.5).

Limitation (documented in ``docs/m4_mcp.md``): both checks are lexical/structural over names. A heavily
rewritten copy (e.g. every component renamed by the user) can evade them.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

TEXT_THRESHOLD = 0.75
STRUCTURE_THRESHOLD = 0.5
MIN_LINES = 3
MIN_TRIGRAMS = 6
MIN_TRIPLES = 2

RULE_ID = "reference_matches_excluded_item"
MESSAGE = (
    "The reference diagram for the agent matches a diagram of an item excluded for this generation "
    "(the source item or a near-duplicate). Use your own reference diagram."
)

_FENCE_RE = re.compile(r"```(?:plantuml|puml|uml)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_BLOCK_COMMENT_RE = re.compile(r"/'.*?'/", re.DOTALL)
_TOKEN_RE = re.compile(r"[a-z0-9]+|[^a-z0-9\s]")


def _strip_fences(text: str) -> str:
    blocks = _FENCE_RE.findall(text)
    return blocks[-1] if blocks else text


def normalized_lines(text: str) -> list[str]:
    """Lowercased content lines without fences, ``@start/@enduml``, comments and whitespace."""
    text = _BLOCK_COMMENT_RE.sub("", _strip_fences(text).lower())
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("'") or line.startswith("@start") or line.startswith("@end"):
            continue
        squeezed = re.sub(r"\s+", "", line)
        if squeezed:
            out.append(squeezed)
    return sorted(out)


def _trigrams(text: str) -> set[tuple[str, ...]]:
    grams: set[tuple[str, ...]] = set()
    text = _BLOCK_COMMENT_RE.sub("", _strip_fences(text).lower())
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("'") or line.startswith("@start") or line.startswith("@end"):
            continue
        tokens = _TOKEN_RE.findall(line)
        grams.update(tuple(tokens[i:i + 3]) for i in range(len(tokens) - 2))
    return grams


def _containment(a: set[Any], b: set[Any], minimum: int) -> float:
    """Shared fraction of the smaller set (0 when the smaller set is too small to be telling)."""
    small = min(len(a), len(b))
    if small < minimum:
        return 0.0
    return len(a & b) / small


def normalize_name(name: str) -> str:
    name = name.strip().lower()
    if name.endswith("_i"):
        name = name[:-2]
    return re.sub(r"[^a-z0-9]", "", name)


def relation_triples(text: str) -> set[tuple[str, str, str]] | None:
    """Normalised ``(source, relation, target)`` triples, or None when the diagram does not parse."""
    from uml_generator.evalutation.plantuml_parser import Parser

    try:
        diagram = Parser(text=_strip_fences(text).strip()).parse()
    except Exception:  # noqa: BLE001 - any parser failure: text check only
        return None
    return {(normalize_name(e.source), e.relation.value, normalize_name(e.target)) for e in diagram.edges}


def jaccard(a: set[Any], b: set[Any]) -> float:
    if len(a) < MIN_TRIPLES or len(b) < MIN_TRIPLES:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass(frozen=True)
class Fingerprint:
    lines: set[str]
    trigrams: set[tuple[str, ...]]
    triples: set[tuple[str, str, str]] | None

    @classmethod
    def of(cls, text: str) -> "Fingerprint":
        return cls(set(normalized_lines(text)), _trigrams(text), relation_triples(text))


def similarity(reference: Fingerprint, other: Fingerprint) -> tuple[float, float]:
    """(text score, structural score) of two diagrams."""
    text = max(_containment(reference.lines, other.lines, MIN_LINES),
               _containment(reference.trigrams, other.trigrams, MIN_TRIGRAMS))
    structure = 0.0
    if reference.triples is not None and other.triples is not None:
        structure = jaccard(reference.triples, other.triples)
    return text, structure


def matches(reference: str | Fingerprint, diagram: str | Fingerprint) -> bool:
    ref = reference if isinstance(reference, Fingerprint) else Fingerprint.of(reference)
    other = diagram if isinstance(diagram, Fingerprint) else Fingerprint.of(diagram)
    text, structure = similarity(ref, other)
    return text >= TEXT_THRESHOLD or structure >= STRUCTURE_THRESHOLD


def _canonical(item_id: str) -> str:
    return item_id.strip().replace("/", "_", 1)


def excluded_diagrams(exclude_item_ids: Iterable[str], store: Mapping[str, Any] | None = None) -> list[str]:
    """Every stored diagram variant of the excluded items (unknown ids are skipped)."""
    if store is None:
        from uml_generator.storage.dataset_store import get_dataset_store

        store = get_dataset_store()
    wanted = {_canonical(i) for i in exclude_item_ids if i and i.strip()}
    if not wanted:
        return []
    out: list[str] = []
    for key, item in store.items():
        if _canonical(key) in wanted or item.make_item_id() in wanted:
            out.extend(d.content for d in item.diagrams if d.content)
    return out


def reference_matches_excluded(
    reference: str | None, exclude_item_ids: Iterable[str], store: Mapping[str, Any] | None = None,
) -> bool:
    """True when the user's reference is a (near-)copy of any variant of any excluded item's diagrams."""
    if not reference or not reference.strip():
        return False
    diagrams = excluded_diagrams(exclude_item_ids, store)
    if not diagrams:
        return False
    ref = Fingerprint.of(reference)
    return any(matches(ref, d) for d in diagrams)
