"""Text helpers: tokenisation (an approximation of Elasticsearch's ``english`` analyser), sentence
splitting, term highlighting and readable names of diagram elements.

Snippets are HTML-safe strings: the text is escaped and matches are wrapped in ``<mark>`` tags (the
Elasticsearch backend uses the same tags and the ``html`` encoder).
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterable, Sequence

HIGHLIGHT_PRE = "<mark>"
HIGHLIGHT_POST = "</mark>"
SNIPPET_LENGTH = 200

# Lucene's English stop words (the default of Elasticsearch's `english` analyser).
STOP_WORDS = frozenset(
    "a an and are as at be but by for if in into is it no not of on or such that the their then there "
    "these they this to was will with".split()
)

_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[\"“'(\[]?[A-Z0-9])|\n+")


def stem(token: str) -> str:
    """A light English stemmer (plural and common suffixes); enough for term matching in tests and
    offline use. Elasticsearch uses the Porter stemmer of the ``english`` analyser instead."""
    if len(token) <= 3 or token.isdigit():
        return token
    for suffix, replacement in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            if suffix == "s" and token.endswith(("ss", "us", "is")):
                return token
            return token[: len(token) - len(suffix)] + replacement
    return token


def split_identifier(name: str) -> str:
    """Readable words of a diagram element name: ``Getter_Setter_I`` -> ``Getter Setter``,
    ``WebClient`` -> ``Web Client``."""
    name = re.sub(r"_I$", "", name.strip())
    name = name.replace("_", " ")
    name = _CAMEL_RE.sub(" ", name)
    return " ".join(name.split())


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def tokenize(text: str) -> list[str]:
    """Lower-cased, stop-word-free, stemmed tokens (identifiers are split first)."""
    tokens: list[str] = []
    for word in _WORD_RE.findall(_CAMEL_RE.sub(" ", text)):
        token = word.lower()
        if token in STOP_WORDS:
            continue
        tokens.append(stem(token))
    return tokens


def split_sentences(text: str) -> list[str]:
    """Sentences of a specification (line breaks also end a sentence)."""
    sentences = [s.strip() for s in _SENTENCE_RE.split(text or "")]
    return [s for s in sentences if s]


def sentence_windows(text: str, size: int = 2) -> list[str]:
    """Overlapping windows of ``size`` consecutive sentences (stride 1); one window if the text is short."""
    sentences = split_sentences(text)
    if len(sentences) <= size:
        return [" ".join(sentences)] if sentences else []
    return [" ".join(sentences[i : i + size]) for i in range(len(sentences) - size + 1)]


def truncate(text: str, length: int = SNIPPET_LENGTH) -> str:
    text = " ".join(text.split())
    if len(text) <= length:
        return text
    cut = text[:length].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + " …"


def mark_terms(text: str, terms: Iterable[str]) -> str:
    """Escapes ``text`` and wraps the words whose stem is in ``terms`` in ``<mark>`` tags."""
    terms = set(terms)
    out: list[str] = []
    last = 0
    for match in _WORD_RE.finditer(text):
        word = match.group(0)
        out.append(html.escape(text[last : match.start()]))
        lowered = word.lower()
        if lowered not in STOP_WORDS and stem(lowered) in terms:
            out.append(f"{HIGHLIGHT_PRE}{html.escape(word)}{HIGHLIGHT_POST}")
        else:
            out.append(html.escape(word))
        last = match.end()
    out.append(html.escape(text[last:]))
    return "".join(out)


def highlight(text: str, query: str, *, fragments: int = 2, length: int = SNIPPET_LENGTH) -> str | None:
    """Simple term highlighting (in-memory backend): the ``fragments`` sentences with the most
    distinct query terms, in document order, with the matches marked. None if nothing matches."""
    terms = set(tokenize(query))
    if not terms:
        return None
    scored: list[tuple[int, int, str]] = []
    for position, sentence in enumerate(split_sentences(text)):
        hits = len(terms & set(tokenize(sentence)))
        if hits:
            scored.append((hits, position, sentence))
    if not scored:
        return None
    best = sorted(sorted(scored, key=lambda s: (-s[0], s[1]))[:fragments], key=lambda s: s[1])
    per_fragment = max(60, length // len(best))
    return " … ".join(
        mark_terms(truncate(sentence, per_fragment).removesuffix(" …"), terms) for _, _, sentence in best
    )


def escape(text: str) -> str:
    return html.escape(text)


def join_marked(names: Sequence[str], marked: set[str]) -> str:
    return ", ".join(
        f"{HIGHLIGHT_PRE}{html.escape(n)}{HIGHLIGHT_POST}" if n in marked else html.escape(n) for n in names
    )
