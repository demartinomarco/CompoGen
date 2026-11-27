"""In-memory ``SearchBackend``: Okapi BM25 (k1=1.2, b=0.75, ``best_fields`` over boosted fields like the
Elasticsearch query) and exact cosine kNN. Used by the tests and for offline use without Elasticsearch;
an index can be saved to / loaded from a JSON snapshot.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from uml_generator.search.backend import BackendHit, Filters, IndexInfo, ResultSet
from uml_generator.search.documents import DocKind
from uml_generator.search.text import highlight as highlight_text
from uml_generator.search.text import tokenize

# (field, boost) searched lexically per kind, and the field highlighted.
LEXICAL_FIELDS: dict[DocKind, tuple[tuple[str, float], ...]] = {
    DocKind.SPECS: (("title", 2.0), ("text", 1.0)),
    DocKind.DIAGRAMS: (("text_repr", 1.0),),
}
HIGHLIGHT_FIELD = {DocKind.SPECS: "text", DocKind.DIAGRAMS: "text_repr"}

K1 = 1.2
B = 0.75


class _FieldStats:
    def __init__(self, docs: list[dict[str, Any]], field: str) -> None:
        self.tokens = [Counter(tokenize(str(d.get(field) or ""))) for d in docs]
        self.lengths = [sum(c.values()) for c in self.tokens]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        self.df: Counter[str] = Counter()
        for counter in self.tokens:
            self.df.update(counter.keys())
        self.n = len(docs)

    def score(self, i: int, terms: list[str]) -> float:
        total = 0.0
        for term in terms:
            tf = self.tokens[i].get(term, 0)
            if not tf:
                continue
            df = self.df[term]
            idf = math.log(1 + (self.n - df + 0.5) / (df + 0.5))
            norm = K1 * (1 - B + B * self.lengths[i] / (self.avg or 1.0))
            total += idf * tf * (K1 + 1) / (tf + norm)
        return total


class _Index:
    def __init__(self, kind: DocKind, docs: list[dict[str, Any]]) -> None:
        self.kind = kind
        self.docs = sorted(docs, key=lambda d: d["id"])
        self.fields = {f: _FieldStats(self.docs, f) for f, _ in LEXICAL_FIELDS[kind]}
        vectors = [d.get("embedding") for d in self.docs]
        if self.docs and all(v is not None for v in vectors):
            matrix = np.asarray(vectors, dtype=np.float32)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            self.matrix = matrix / np.clip(norms, 1e-12, None)
        else:
            self.matrix = None


class InMemoryBackend:
    name = "memory"

    def __init__(self, prefix: str = "compogen") -> None:
        self.prefix = prefix
        self._versions: dict[str, tuple[IndexInfo, dict[DocKind, _Index]]] = {}
        self._active: str | None = None

    # lifecycle ------------------------------------------------------------------------------------

    def current(self) -> IndexInfo | None:
        return self._versions[self._active][0] if self._active else None

    def has_version(self, version: str) -> bool:
        return version in self._versions

    def create_version(self, info: IndexInfo, specs: list[dict[str, Any]], diagrams: list[dict[str, Any]]) -> None:
        self._versions[info.version] = (
            info,
            {DocKind.SPECS: _Index(DocKind.SPECS, specs), DocKind.DIAGRAMS: _Index(DocKind.DIAGRAMS, diagrams)},
        )

    def activate(self, version: str, *, drop_old: bool = True) -> None:
        if version not in self._versions:
            raise KeyError(version)
        self._active = version
        if drop_old:
            self._versions = {version: self._versions[version]}

    def _index(self, kind: DocKind) -> _Index:
        from uml_generator.search.backend import IndexNotReadyError

        if self._active is None:
            raise IndexNotReadyError("The search index has not been built.")
        return self._versions[self._active][1][kind]

    # queries --------------------------------------------------------------------------------------

    def lexical(
        self, kind: DocKind, query: str, filters: Filters, *, offset: int, size: int, highlight: bool
    ) -> ResultSet:
        index = self._index(kind)
        terms = tokenize(query)
        scored: list[tuple[float, int]] = []
        for i, doc in enumerate(index.docs):
            if not filters.matches(kind, doc):
                continue
            score = max(index.fields[f].score(i, terms) * boost for f, boost in LEXICAL_FIELDS[kind])
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda s: (-s[0], index.docs[s[1]]["id"]))
        hits = []
        for score, i in scored[offset : offset + size]:
            doc = index.docs[i]
            snippet = highlight_text(str(doc.get(HIGHLIGHT_FIELD[kind]) or ""), query) if highlight else None
            hits.append(BackendHit(doc=doc, score=float(score), highlight=snippet))
        return ResultSet(total=len(scored), hits=hits)

    def vector(self, kind: DocKind, vector: Sequence[float], filters: Filters, *, offset: int, size: int) -> ResultSet:
        index = self._index(kind)
        selected = [i for i, d in enumerate(index.docs) if filters.matches(kind, d)]
        if not selected or index.matrix is None:
            return ResultSet(total=0, hits=[])
        query = np.asarray(vector, dtype=np.float32)
        query = query / max(float(np.linalg.norm(query)), 1e-12)
        scores = index.matrix[selected] @ query
        order = sorted(range(len(selected)), key=lambda j: (-float(scores[j]), index.docs[selected[j]]["id"]))
        hits = [
            BackendHit(doc=index.docs[selected[j]], score=float(scores[j])) for j in order[offset : offset + size]
        ]
        return ResultSet(total=len(selected), hits=hits)

    def find(self, kind: DocKind, filters: Filters, *, limit: int = 1000) -> list[dict[str, Any]]:
        return [d for d in self._index(kind).docs if filters.matches(kind, d)][:limit]

    # snapshots ------------------------------------------------------------------------------------

    def save_snapshot(self, path: Path) -> None:
        if self._active is None:
            raise ValueError("Nothing to save: no active index.")
        info, indices = self._versions[self._active]
        payload = {
            "info": info.to_dict(),
            "specs": indices[DocKind.SPECS].docs,
            "diagrams": indices[DocKind.DIAGRAMS].docs,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def load_snapshot(self, path: Path) -> IndexInfo:
        payload = json.loads(path.read_text(encoding="utf-8"))
        info = IndexInfo.from_dict(payload["info"])
        self.create_version(info, payload["specs"], payload["diagrams"])
        self.activate(info.version)
        return info

    @classmethod
    def from_snapshot(cls, path: Path) -> "InMemoryBackend":
        backend = cls()
        backend.load_snapshot(path)
        return backend
