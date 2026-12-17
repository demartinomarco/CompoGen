"""Compatibility alias: the HTTP client of the search service lives in ``uml_generator.prompts.retrieval``.

M1's and M2's clients were merged into ``prompts.retrieval.HttpExampleRetriever`` (the single
``ExampleRetriever`` HTTP implementation: M0 contract handling, paging, one example per item, item cache per
index version, ``index_version`` / ``last_index_version``). This module only re-exports the names.
"""
from __future__ import annotations

from uml_generator.prompts.retrieval import (
    DEFAULT_SEARCH_SERVICE_URL,
    SEARCH_SERVICE_URL_VARIABLE as SEARCH_SERVICE_URL_ENV,
    HttpExampleRetriever,
    RetrievedExample,
    SearchServiceError,
)

__all__ = [
    "DEFAULT_SEARCH_SERVICE_URL",
    "SEARCH_SERVICE_URL_ENV",
    "HttpExampleRetriever",
    "RetrievedExample",
    "SearchServiceError",
]
