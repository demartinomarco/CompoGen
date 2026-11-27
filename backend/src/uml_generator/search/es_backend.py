"""Elasticsearch 8 ``SearchBackend``.

- Lexical: ``multi_match`` (``best_fields``) with the ``english`` analyser; snippets from the unified
  highlighter (``html`` encoder, ``<mark>`` tags).
- Semantic: exact cosine kNN with ``script_score`` over the filtered documents (``cosineSimilarity`` on
  the ``dense_vector`` field). With about 30 base diagrams and 17 specifications brute force is exact and
  cheap, and ``total`` stays stable across pages. The field is also indexed for approximate ``knn``
  (HNSW, cosine) should the corpus grow.
- The ``IndexInfo`` is stored in the ``_meta`` of the specs index mapping.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from uml_generator.search.backend import BackendHit, Filters, IndexInfo, IndexNotReadyError, ResultSet
from uml_generator.search.documents import DocKind
from uml_generator.search.text import HIGHLIGHT_POST, HIGHLIGHT_PRE, SNIPPET_LENGTH

ELASTICSEARCH_URL_ENV = "ELASTICSEARCH_URL"

LEXICAL_FIELDS = {DocKind.SPECS: ["title^2", "text"], DocKind.DIAGRAMS: ["text_repr"]}
MAX_RESULT_WINDOW = 10_000  # Elasticsearch default index.max_result_window
HIGHLIGHT_FIELD = {DocKind.SPECS: "text", DocKind.DIAGRAMS: "text_repr"}

_KEYWORD = {"type": "keyword"}
_ENGLISH = {"type": "text", "analyzer": "english"}


def mappings(kind: DocKind, dims: int, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    common = {
        "id": _KEYWORD,
        "item_id": _KEYWORD,
        "dataset": _KEYWORD,
        "item": _KEYWORD,
        "source": _KEYWORD,
        "title": {**_ENGLISH, "fields": {"raw": _KEYWORD}},
        "alternatives": _KEYWORD,
    }
    if dims > 0:  # lexical-only indices (dims 0) have no vectors
        common["embedding"] = {"type": "dense_vector", "dims": dims, "index": True, "similarity": "cosine"}
    if kind == DocKind.SPECS:
        properties = {
            **common,
            "domain": _KEYWORD,
            "text": _ENGLISH,
            "windows": {"type": "object", "enabled": False},
        }
    else:
        properties = {
            **common,
            "diagram_id": _KEYWORD,
            "index": {"type": "integer"},
            "tag": _KEYWORD,
            "architectural_style": _KEYWORD,
            "puml": {"type": "text", "index": False},
            "components": _KEYWORD,
            "interfaces": _KEYWORD,
            "text_repr": _ENGLISH,
            "graph": {"type": "object", "enabled": False},
        }
    body: dict[str, Any] = {"dynamic": "strict", "properties": properties}
    if meta:
        body["_meta"] = meta
    return body


def es_filter(kind: DocKind, filters: Filters) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = []
    if filters.datasets is not None:
        clauses.append({"terms": {"dataset": list(filters.datasets)}})
    if filters.item_ids is not None:
        clauses.append({"terms": {"item_id": list(filters.item_ids)}})
    if filters.sources:
        clauses.append({"terms": {"source": list(filters.sources)}})
    if kind == DocKind.DIAGRAMS and filters.tags:
        clauses.append({"terms": {"tag": list(filters.tags)}})
    query: dict[str, Any] = {"filter": clauses}
    if filters.exclude_item_ids:
        query["must_not"] = [{"terms": {"item_id": list(filters.exclude_item_ids)}}]
    return {"bool": query}


class ElasticsearchBackend:
    name = "elasticsearch"

    def __init__(self, client: Any, prefix: str = "compogen") -> None:
        self.client = client
        self.prefix = prefix

    @classmethod
    def from_url(cls, url: str, prefix: str = "compogen", **kwargs: Any) -> "ElasticsearchBackend":
        from elasticsearch import Elasticsearch

        return cls(Elasticsearch(url, request_timeout=kwargs.pop("request_timeout", 30), **kwargs), prefix)

    # names ----------------------------------------------------------------------------------------

    def alias(self, kind: DocKind) -> str:
        return f"{self.prefix}-{kind.value}"

    def index_name(self, kind: DocKind, version: str) -> str:
        return f"{self.prefix}-{kind.value}-{version}".lower()

    # lifecycle ------------------------------------------------------------------------------------

    def current(self) -> IndexInfo | None:
        try:
            response = self.client.indices.get_mapping(index=self.alias(DocKind.SPECS))
        except Exception as exc:  # NotFoundError, connection errors
            if type(exc).__name__ == "NotFoundError":
                return None
            raise IndexNotReadyError(f"Elasticsearch is not reachable: {type(exc).__name__}") from exc
        for body in dict(response).values():
            meta = body.get("mappings", {}).get("_meta")
            if meta:
                return IndexInfo.from_dict(meta)
        return None

    def has_version(self, version: str) -> bool:
        return all(bool(self.client.indices.exists(index=self.index_name(k, version))) for k in DocKind)

    def create_version(self, info: IndexInfo, specs: list[dict[str, Any]], diagrams: list[dict[str, Any]]) -> None:
        from elasticsearch import helpers

        for kind, docs in ((DocKind.SPECS, specs), (DocKind.DIAGRAMS, diagrams)):
            name = self.index_name(kind, info.version)
            self.client.indices.delete(index=name, ignore_unavailable=True)
            self.client.indices.create(
                index=name,
                settings={"number_of_shards": 1, "number_of_replicas": 0},
                mappings=mappings(kind, info.dims, info.to_dict() if kind == DocKind.SPECS else None),
            )
            helpers.bulk(
                self.client,
                ({"_index": name, "_id": doc["id"], "_source": doc} for doc in docs),
                refresh="wait_for",
            )

    def activate(self, version: str, *, drop_old: bool = True) -> None:
        actions: list[dict[str, Any]] = []
        old: set[str] = set()
        for kind in DocKind:
            alias = self.alias(kind)
            target = self.index_name(kind, version)
            if self.client.indices.exists_alias(name=alias):
                for index in dict(self.client.indices.get_alias(name=alias)):
                    if index != target:
                        actions.append({"remove": {"index": index, "alias": alias}})
                        old.add(index)
            actions.append({"add": {"index": target, "alias": alias}})
        self.client.indices.update_aliases(actions=actions)
        if drop_old:
            pattern = [f"{self.prefix}-{k.value}-*" for k in DocKind]
            current = {self.index_name(k, version) for k in DocKind}
            existing = set(dict(self.client.indices.get(index=",".join(pattern), ignore_unavailable=True)))
            for index in sorted((existing | old) - current):
                self.client.indices.delete(index=index, ignore_unavailable=True)

    # queries --------------------------------------------------------------------------------------

    def _search(self, kind: DocKind, **body: Any) -> dict[str, Any]:
        if body.get("from_", 0) + body.get("size", 10) > MAX_RESULT_WINDOW:
            # Beyond index.max_result_window ES answers 400: return the total with an empty page.
            body = {**body, "from_": 0, "size": 0}
            body.pop("highlight", None)
        try:
            return dict(self.client.search(index=self.alias(kind), track_total_hits=True, track_scores=True, **body))
        except Exception as exc:
            if type(exc).__name__ == "NotFoundError":
                raise IndexNotReadyError("The search index has not been built.") from exc
            if "Connection" in type(exc).__name__ or "Timeout" in type(exc).__name__:
                raise IndexNotReadyError(f"Elasticsearch is not reachable ({type(exc).__name__}).") from exc
            status = getattr(getattr(exc, "meta", None), "status", None)
            if isinstance(status, int) and status >= 500:  # e.g. no shards available yet
                raise IndexNotReadyError(f"Elasticsearch is unavailable ({type(exc).__name__}).") from exc
            raise

    def lexical(
        self, kind: DocKind, query: str, filters: Filters, *, offset: int, size: int, highlight: bool
    ) -> ResultSet:
        body: dict[str, Any] = {
            "query": {
                "bool": {
                    "must": [{"multi_match": {"query": query, "fields": LEXICAL_FIELDS[kind], "type": "best_fields"}}],
                    **es_filter(kind, filters)["bool"],
                }
            },
            "from_": offset,
            "size": size,
            "sort": [{"_score": "desc"}, {"id": "asc"}],
        }
        if highlight:
            field = HIGHLIGHT_FIELD[kind]
            body["highlight"] = {
                "encoder": "html",
                "pre_tags": [HIGHLIGHT_PRE],
                "post_tags": [HIGHLIGHT_POST],
                "fields": {field: {"fragment_size": SNIPPET_LENGTH // 2, "number_of_fragments": 2}},
            }
        response = self._search(kind, **body)
        hits = []
        for hit in response["hits"]["hits"]:
            fragments = (hit.get("highlight") or {}).get(HIGHLIGHT_FIELD[kind])
            hits.append(
                BackendHit(
                    doc=hit["_source"],
                    score=float(hit["_score"] if hit.get("_score") is not None else hit["sort"][0]),
                    highlight=" … ".join(fragments) if fragments else None,
                )
            )
        return ResultSet(total=int(response["hits"]["total"]["value"]), hits=hits)

    def vector(self, kind: DocKind, vector: Sequence[float], filters: Filters, *, offset: int, size: int) -> ResultSet:
        body = {
            "query": {
                "script_score": {
                    "query": es_filter(kind, filters),
                    "script": {
                        "source": "cosineSimilarity(params.q, 'embedding') + 1.0",
                        "params": {"q": [float(x) for x in vector]},
                    },
                }
            },
            "from_": offset,
            "size": size,
            "sort": [{"_score": "desc"}, {"id": "asc"}],
        }
        response = self._search(kind, **body)
        hits = [
            BackendHit(doc=hit["_source"], score=float((hit.get("_score") or hit["sort"][0])) - 1.0)
            for hit in response["hits"]["hits"]
        ]
        return ResultSet(total=int(response["hits"]["total"]["value"]), hits=hits)

    def find(self, kind: DocKind, filters: Filters, *, limit: int = 1000) -> list[dict[str, Any]]:
        response = self._search(kind, query=es_filter(kind, filters), size=limit, sort=[{"id": "asc"}])
        return [hit["_source"] for hit in response["hits"]["hits"]]
