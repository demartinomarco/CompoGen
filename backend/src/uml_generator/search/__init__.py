"""Search / IR over the public datasets (PLAN M2).

- ``documents``: index documents (specifications, base diagrams) built from the dataset store.
- ``backend``: the ``SearchBackend`` interface; ``memory_backend`` (BM25 + exact cosine, tests and
  offline use) and ``es_backend`` (Elasticsearch 8) implement it.
- ``embedding``: the embedders used to index and query (remote endpoint, or a hashing embedder offline).
- ``indexer``: idempotent, versioned index builds (``python -m uml_generator.tools.build_search_index``).
- ``structural``: graph-similarity re-ranking of kNN candidates.
- ``service``: the request handling behind ``services/search/app.py``.
- ``client``: alias of ``prompts.retrieval.HttpExampleRetriever`` (the single HTTP client, RAG examples).

The service import path stays light: no torch, llama_cpp or sentence-transformers at import time.
"""
