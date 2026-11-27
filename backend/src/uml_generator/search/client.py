"""HTTP client of the search service for RAG / similarity-based few-shot selection (M1).

``HttpExampleRetriever`` implements M1's ``ExampleRetriever`` protocol (``uml_generator/prompts/retrieval.py``,
merged separately) by duck typing::

    retrieve(query_text, *, k, mode: "lexical" | "semantic", datasets, exclude_item_ids, target="spec"|"diagram")
        -> list[RetrievedExample]

M1 also ships its own ``prompts.retrieval.HttpExampleRetriever`` against the same routes; both work with this
service (``tests/m2_search_api_test.py`` checks M1's client when it is importable). This one adds paging
(more than one page when exclusions or duplicate items thin out the hits) and an item cache per index version.

``RetrievedExample`` here has the same fields as M1's (``item_id, diagram_id, score, specification, diagram``);
after the merge M1 can import its own class and map these one to one, or use these objects as they are.

Each example is one dataset item (no two examples from the same item). With ``target="specifications"``
(default) the specifications are searched and the item's first base diagram (``v0_base``) is the example
diagram, like ICSA's few-shot examples use base diagrams. With ``target="diagrams"`` the base diagrams are
searched from the text (semantic only) and the best-matching diagram of each item is used.
"""
from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import requests

SEARCH_SERVICE_URL_ENV = "SEARCH_SERVICE_URL"
DEFAULT_SEARCH_SERVICE_URL = "http://search:8000"


@dataclass(frozen=True)
class RetrievedExample:
    item_id: str
    diagram_id: str
    score: float
    specification: str
    diagram: str


class SearchServiceError(RuntimeError):
    pass


class HttpExampleRetriever:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        target: Literal["specifications", "diagrams"] = "specifications",
        timeout: float = 30.0,
        session: Any | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get(SEARCH_SERVICE_URL_ENV) or DEFAULT_SEARCH_SERVICE_URL).rstrip("/")
        if target not in ("specifications", "diagrams"):
            raise ValueError(f"Unknown target {target!r}.")
        self.target = target
        self.timeout = timeout
        self.session = session or requests.Session()
        self.last_index_version: str | None = None
        self._items: dict[tuple[str | None, str], dict[str, Any]] = {}

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        response = self.session.post(f"{self.base_url}{path}", json=body, timeout=self.timeout)
        if response.status_code != 200:
            raise SearchServiceError(f"Search service returned HTTP {response.status_code} for {path}.")
        return response.json()

    def _item(self, item_id: str) -> dict[str, Any]:
        key = (self.last_index_version, item_id)
        if key not in self._items:
            response = self.session.get(f"{self.base_url}/v1/items/{item_id}", timeout=self.timeout)
            if response.status_code != 200:
                raise SearchServiceError(f"Search service returned HTTP {response.status_code} for item {item_id!r}.")
            self._items[key] = response.json()
        return self._items[key]

    def retrieve(
        self,
        query_text: str,
        *,
        k: int,
        mode: Literal["lexical", "semantic"] = "lexical",
        datasets: Sequence[str] | None = None,
        exclude_item_ids: Sequence[str] = (),
        target: Literal["spec", "diagram"] | None = None,
    ) -> list[RetrievedExample]:
        """``target`` (M1 protocol: ``"spec"`` | ``"diagram"``) overrides the instance's target."""
        if k <= 0:
            return []
        search_target = self.target if target is None else ("diagrams" if target == "diagram" else "specifications")
        if search_target == "diagrams" and mode != "semantic":
            raise ValueError("Diagram search from text is semantic only.")
        path = f"/v1/search/{search_target}/from-text"
        page_size = min(max(k, 10), 50)
        examples: list[RetrievedExample] = []
        seen: set[str] = set()
        page = 1
        while len(examples) < k:
            body = {
                "query": query_text,
                "mode": mode,
                "datasets": list(datasets) if datasets is not None else None,
                "exclude_item_ids": list(exclude_item_ids),
                "page": page,
                "page_size": page_size,
                "with_snippets": False,
            }
            result = self._post(path, body)
            self.last_index_version = result.get("index_version")
            for hit in result["hits"]:
                item_id = hit["item_id"]
                if item_id in seen or item_id in exclude_item_ids:
                    continue
                item = self._item(item_id)
                diagrams = {d["diagram_id"]: d["content"] for d in item["diagrams"]}
                diagram_id = hit.get("diagram_id") or next(iter(diagrams), None)
                if diagram_id is None or diagram_id not in diagrams:
                    continue
                seen.add(item_id)
                examples.append(
                    RetrievedExample(
                        item_id=item_id,
                        diagram_id=diagram_id,
                        score=float(hit["score"]),
                        specification=item["specification"],
                        diagram=diagrams[diagram_id],
                    )
                )
                if len(examples) == k:
                    break
            if page * page_size >= result["total"] or not result["hits"]:
                break
            page += 1
        return examples
