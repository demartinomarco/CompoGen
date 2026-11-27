"""Small lexical text utilities for prompting (PLAN M1): tokenizer, BM25 and shingle overlap.

Self-contained on purpose (no search engine): the dataset corpus has fewer than 20 specifications, and
the in-process retriever must work for CLI runs without the search service. The M2 search service uses
Elasticsearch BM25, whose scores differ in scale (but not much in ranking) from these.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# A short English stop-word list: enough to keep BM25 from ranking on function words.
STOP_WORDS = frozenset(
    """
    a an and are as at be been but by can could did do does each for from had has have he her his
    how i if in into is it its may might more most must no not of on or our shall should so some such
    than that the their them then there these they this those through to too under up us was we were
    what when where which while who whom why will with would you your
    """.split()
)


def tokenize(text: str, *, drop_stop_words: bool = True) -> list[str]:
    """Lower-cases ``text`` and splits it into alphanumeric tokens.

    Underscores and punctuation separate tokens, so PlantUML names (``Order_Management_I``) are split
    into words. Single-character tokens and (optionally) stop words are dropped.
    """
    tokens = _TOKEN_RE.findall(text.lower())
    return [
        token
        for token in tokens
        if len(token) > 1 and not (drop_stop_words and token in STOP_WORDS)
    ]


@dataclass
class BM25Index:
    """Okapi BM25 over a fixed list of documents (``k1=1.2``, ``b=0.75``, Lucene-style IDF)."""

    documents: Sequence[str]
    k1: float = 1.2
    b: float = 0.75
    _term_freqs: list[Counter[str]] = field(init=False, repr=False)
    _lengths: list[int] = field(init=False, repr=False)
    _avg_length: float = field(init=False, repr=False)
    _idf: dict[str, float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._term_freqs = [Counter(tokenize(document)) for document in self.documents]
        self._lengths = [sum(tf.values()) for tf in self._term_freqs]
        self._avg_length = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        doc_freq: Counter[str] = Counter()
        for tf in self._term_freqs:
            doc_freq.update(tf.keys())
        n = len(self.documents)
        self._idf = {
            term: math.log(1.0 + (n - df + 0.5) / (df + 0.5)) for term, df in doc_freq.items()
        }

    def scores(self, query: str) -> list[float]:
        """BM25 score of every document for ``query`` (same order as ``documents``)."""
        query_terms = Counter(tokenize(query))
        scores: list[float] = []
        for tf, length in zip(self._term_freqs, self._lengths):
            score = 0.0
            norm = self.k1 * (1.0 - self.b + self.b * (length / self._avg_length if self._avg_length else 0.0))
            for term, query_count in query_terms.items():
                freq = tf.get(term)
                if not freq:
                    continue
                score += query_count * self._idf[term] * (freq * (self.k1 + 1.0)) / (freq + norm)
            scores.append(score)
        return scores


def shingles(text: str, size: int = 3) -> set[tuple[str, ...]]:
    """Word ``size``-grams of ``text`` (stop words kept, so phrasing matters)."""
    tokens = tokenize(text, drop_stop_words=False)
    if len(tokens) < size:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def shingle_containment(query: set[tuple[str, ...]], document: set[tuple[str, ...]]) -> float:
    """Share of the query's shingles that also occur in the document (0 for an empty query)."""
    if not query:
        return 0.0
    return len(query & document) / len(query)
