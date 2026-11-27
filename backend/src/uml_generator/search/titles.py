"""Readable titles of dataset items, derived from the specification text.

The datasets have no titles, so one is derived deterministically (first rule that applies):

1. **Named system**: the first CamelCase name with at least two capitals in the first two sentences
   (``LiveEventRecommender``, ``PubCoReader``, ``PoliFlix``). All-caps acronyms do not count.
2. **Named subject**: a first sentence of the form ``<Name> is a ...`` (``Copilot``).
3. **Described application**: ``The application is a <description> designed/that/which/to/for ...``
   gives the capitalised description (LiSSA: ``Web-based online store``).
4. **First sentence**: the first sentence without a leading ``Consider the following problem:``,
   capitalised and cut at a word boundary (about 70 characters).
5. ``<dataset> <item>`` if the specification is empty.
"""
from __future__ import annotations

import re

from uml_generator.search.text import split_sentences, truncate

TITLE_LENGTH = 70

_CAMEL_NAME_RE = re.compile(r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+)\b")
_SUBJECT_RE = re.compile(r"^([A-Z][A-Za-z0-9\-]+) is an? ")
_DESCRIBED_RE = re.compile(
    r"^The (?:application|system|platform|software) is an? (.+?)(?: designed| that| which| to | for |,)",
)
_PREAMBLE_RE = re.compile(r"^(?:Consider the following problem|Problem)\s*:\s*", re.IGNORECASE)
_GENERIC_SUBJECTS = {"The", "This", "It", "A", "An", "Our", "Your", "We"}


def derive_title(specification: str, dataset: str = "", item: str = "") -> str:
    text = _PREAMBLE_RE.sub("", (specification or "").strip())
    sentences = split_sentences(text)
    if not sentences:
        return f"{dataset} {item}".strip() or "Untitled"

    for sentence in sentences[:2]:
        match = _CAMEL_NAME_RE.search(sentence)
        if match:
            return match.group(1)

    first = sentences[0]
    match = _SUBJECT_RE.match(first)
    if match and match.group(1) not in _GENERIC_SUBJECTS:
        return match.group(1)

    match = _DESCRIBED_RE.match(first)
    if match:
        return _capitalise(truncate(match.group(1), TITLE_LENGTH))

    return _capitalise(truncate(first.rstrip("."), TITLE_LENGTH))


def _capitalise(text: str) -> str:
    return text[:1].upper() + text[1:]
