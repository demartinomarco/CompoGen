"""Guard on the user-provided agent reference diagram (PLAN M4, owner decision: no leaks).

The agent may compare its candidates against a reference diagram the user attached to the request
(``agentic.reference_diagram``). That reference must not be (a near-copy of) a diagram of an **excluded**
item (the source item, its leak-filter near-duplicates, client exclusions): otherwise the agent would score
its candidates against the expert answer. Every stored variant of an excluded item is checked (base,
rename, shuffle, shuffle_rename, details), since the variants are near-copies too.

Two checks, either one is a match:

1. **Text.** Lowercase, drop markdown fences, ``@startuml`` / ``@enduml``, comments and all whitespace,
   then compare the sets of lines and of token 3-grams by containment (both directions; the smaller side
   must have at least ``MIN_LINES`` lines / ``MIN_TRIGRAMS`` 3-grams); the normalised relation pairs of the
   structural check (below, ``MIN_EDGES``) count as a third set. Match at ``TEXT_THRESHOLD``.
2. **Structure.** Read the relations leniently (aliases resolved; notes, skinparams etc. skipped), normalise
   names (lowercase alphanumerics, interface markers dropped) and keep unordered ``{kind:name, kind:name}``
   pairs (direction / arrow style ignored). Renamed reference nodes are mapped back by shared neighbours
   (``aligned``), then the pairs are compared by Jaccard. Match at ``STRUCTURE_THRESHOLD``.

Thresholds (measured on the bundled datasets, ``tests/m4_reference_guard_test.py``): the largest
similarity between diagrams of **different** items (109 diagrams, all variants, all pairs) is 0.48 for the text
check (two exam editions of the same course share interface lines) and
0.24 for the structural check; the thresholds are set well above (0.75 and 0.5).

Limitation (documented in ``docs/m4_mcp.md``): both checks are lexical/structural over names. A heavily
rewritten copy (every component and interface renamed by the user) can evade them.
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
MIN_EDGES = 4
ALIGN_MIN_SHARED = 2
ALIGN_ROUNDS = 3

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


# --- structure ----------------------------------------------------------------------------------------
# A lenient reader of component-diagram relations (the project parser accepts only the dataset syntax, so
# notes, skinparams, aliases, swapped sides or other arrow styles would switch the structural check off).
_ENDPOINT = r'(?:\[[^\]]+\]|\(\)\s*"[^"]+"|\(\)\s*[\w.]+|"[^"]+"|[\w.]+)'
_ARROW = r'[-.<>()o0*#|+=^]{0,4}[-.](?:[-.<>()o0*#|+=^]|up|down|left|right|\[[^\]]*\]){0,12}'
_REL_RE = re.compile(rf"^({_ENDPOINT})\s*({_ARROW})\s*({_ENDPOINT})\s*(?::.*)?$", re.IGNORECASE)
_DECL_RE = re.compile(
    rf"^(component|interface|port|portin|portout|node|rectangle|database|queue|artifact)?\s*({_ENDPOINT})"
    rf"\s+as\s+({_ENDPOINT})", re.IGNORECASE)
_DECORATION_RE = re.compile(r"<<[^>]*>>|#\w+\s*$")
_COMPONENT_KEYWORDS = {"component", "node", "rectangle", "database", "queue", "artifact"}
MAX_LINE_CHARS = 300  # longer lines are not relations (bounds the regex work on user input)


def normalize_name(name: str) -> str:
    """Lowercase alphanumerics; interface markers dropped (``Login_I``, ``ILogin``, ``Login Interface``)."""
    name = re.sub(r"^I(?=[A-Z][a-z])", "", name.strip())
    name = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    name = re.sub(r"(?:^|\s)(?:i|if|itf|interface)$", "", name)
    return re.sub(r"interface$", "", name.replace(" ", ""))


def _endpoint(token: str, kind: str | None = None) -> tuple[str | None, str]:
    token = token.strip()
    if token.startswith("["):
        return "c", token[1:-1]
    if token.startswith("()"):
        return "i", token[2:].strip().strip('"')
    if token.startswith('"'):
        return kind or "i", token[1:-1]
    return kind, token


def relation_edges(text: str) -> set[frozenset[str]]:
    """Unordered ``{kind:name, kind:name}`` relation pairs (kind ``c`` component, ``i`` interface).
    Direction, arrow style and relation type are ignored, aliases are resolved."""
    aliases: dict[str, tuple[str, str]] = {}
    edges: set[frozenset[str]] = set()
    for raw in _BLOCK_COMMENT_RE.sub("", _strip_fences(text)).splitlines():
        line = _DECORATION_RE.sub("", raw).strip().rstrip("{").strip()
        if not line or line.startswith("'") or len(line) > MAX_LINE_CHARS:
            continue
        decl = _DECL_RE.match(line)
        if decl:
            keyword = (decl.group(1) or "").lower()
            hint = "c" if keyword in _COMPONENT_KEYWORDS else ("i" if keyword else None)
            shown, alias = decl.group(2), decl.group(3)
            if shown[0] not in '["(' and alias[0] in '["':  # `component A as "Name"`
                shown, alias = alias, shown
            kind, name = _endpoint(shown, hint)
            aliases[alias.strip().strip('"').lower()] = (kind or "c", name)
            continue
        rel = _REL_RE.match(line)
        if not rel:
            continue
        ends = []
        for token in (rel.group(1), rel.group(3)):
            kind, name = _endpoint(token)
            if kind is None:  # bare word: an alias, else an interface (dataset syntax)
                kind, name = aliases.get(name.lower(), ("i", name))
            ends.append(f"{kind}:{normalize_name(name)}")
        if ends[0] != ends[1]:
            edges.add(frozenset(ends))
    return edges


def _adjacency(edges: Iterable[frozenset[str]]) -> dict[str, set[str]]:
    adj: dict[str, set[str]] = {}
    for edge in edges:
        a, b = tuple(edge)
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    return adj


def aligned(reference: set[frozenset[str]], other: set[frozenset[str]]) -> set[frozenset[str]]:
    """The reference edges with renamed nodes mapped back: a reference node absent from ``other`` is renamed
    to the node of ``other`` (same kind, also absent from the reference) it shares the most neighbours with,
    at least ``ALIGN_MIN_SHARED``, when that pairing is the unique best for both. A few rounds, so renamed
    components anchor renamed interfaces and vice versa."""
    adj_other = _adjacency(other)
    current = reference
    for _ in range(ALIGN_ROUNDS):
        adj_ref = _adjacency(current)
        free_ref = [u for u in adj_ref if u not in adj_other]
        free_other = [v for v in adj_other if v not in adj_ref]
        candidates = [
            (shared, u, v) for u in free_ref for v in free_other
            if u[0] == v[0] and (shared := len(adj_ref[u] & adj_other[v])) >= ALIGN_MIN_SHARED
        ]
        best_u: dict[str, list[int]] = {}
        best_v: dict[str, list[int]] = {}
        for shared, u, v in candidates:
            for best, key in ((best_u, u), (best_v, v)):
                top = best.setdefault(key, [0, 0])
                if shared > top[0]:
                    best[key] = [shared, 1]
                elif shared == top[0]:
                    top[1] += 1
        step = {u: v for shared, u, v in candidates
                if best_u[u] == [shared, 1] and best_v[v] == [shared, 1]}
        if not step:
            break
        current = {frozenset(step.get(x, x) for x in e) for e in current}
    return current


def jaccard(a: set[Any], b: set[Any]) -> float:
    if len(a) < MIN_TRIPLES or len(b) < MIN_TRIPLES:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass(frozen=True)
class Fingerprint:
    lines: set[str]
    trigrams: set[tuple[str, ...]]
    edges: set[frozenset[str]]

    @classmethod
    def of(cls, text: str) -> "Fingerprint":
        return cls(set(normalized_lines(text)), _trigrams(text), relation_edges(text))


def similarity(reference: Fingerprint, other: Fingerprint) -> tuple[float, float]:
    """(containment score, structural score) of two diagrams. Containment also covers the normalised relation
    pairs, so a copy padded with invented relations (Jaccard diluted) is still caught."""
    text = max(_containment(reference.lines, other.lines, MIN_LINES),
               _containment(reference.trigrams, other.trigrams, MIN_TRIGRAMS),
               _containment(reference.edges, other.edges, MIN_EDGES))
    return text, jaccard(aligned(reference.edges, other.edges), other.edges)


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
