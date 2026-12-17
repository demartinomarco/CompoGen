"""Build the search indices (PLAN M2) from the datasets in ``resources/data``.

Idempotent: unchanged data + same embedding model = no-op (``--force`` rebuilds). A new version is written
to new indices and the aliases are switched afterwards, so the service keeps answering during a rebuild.

Usage (from ``backend/``)::

    python -m uml_generator.tools.build_search_index                       # Elasticsearch at $ELASTICSEARCH_URL
    python -m uml_generator.tools.build_search_index --backend memory --snapshot search_index.json
    python -m uml_generator.tools.build_search_index --embedder hashing    # offline (no embedding endpoint)
    python -m uml_generator.tools.build_search_index --lexical-only        # no embeddings (lexical modes only)

The search service also checks/builds the index itself at startup (``search/autoindex.py``); this command
is an optional prebuild (compose ``init-search``).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the CompoGen search indices.")
    parser.add_argument("--backend", choices=("elasticsearch", "memory"), default=None,
                        help="Default: elasticsearch if ELASTICSEARCH_URL is set (or --es-url given), else memory.")
    parser.add_argument("--es-url", default=None, help="Elasticsearch URL (default: $ELASTICSEARCH_URL).")
    parser.add_argument("--prefix", default=None, help="Index/alias prefix (default: $SEARCH_INDEX_PREFIX or compogen).")
    parser.add_argument("--snapshot", type=Path, default=None,
                        help="Memory backend: JSON snapshot to write (default: $SEARCH_SNAPSHOT_PATH).")
    parser.add_argument("--data-root", type=Path, default=None, help="Dataset root (default: resources/data).")
    parser.add_argument("--embedder", choices=("remote", "hashing"), default="remote",
                        help="remote: the llama.cpp endpoint (LLAMA_CPP_BASE_URL); hashing: offline test embedder.")
    parser.add_argument("--embedding-model", default=None,
                        help="Remote embedding model (default: $SEARCH_EMBEDDING_MODEL, $DEFAULT_EMBEDDING_MODEL "
                             "or embeddinggemma-2).")
    parser.add_argument("--force", action="store_true", help="Rebuild even if the index is up to date.")
    parser.add_argument("--keep-old", action="store_true", help="Keep older index versions.")
    parser.add_argument("--lexical-only", action="store_true",
                        help="Index the documents without embeddings (no embedding endpoint needed); semantic and "
                             "structural search answer 503 until a full build replaces it.")
    args = parser.parse_args(argv)

    from uml_generator.env import load_project_env

    load_project_env()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    from uml_generator.search.backend import DEFAULT_INDEX_PREFIX
    from uml_generator.search.embedding import HashingEmbedder, RemoteSearchEmbedder
    from uml_generator.search.indexer import build_index

    prefix = args.prefix or os.environ.get("SEARCH_INDEX_PREFIX") or DEFAULT_INDEX_PREFIX
    es_url = args.es_url or os.environ.get("ELASTICSEARCH_URL")
    backend_name = args.backend or ("elasticsearch" if es_url else "memory")

    if backend_name == "elasticsearch":
        if not es_url:
            parser.error("Elasticsearch needs --es-url or ELASTICSEARCH_URL.")
        from uml_generator.search.es_backend import ElasticsearchBackend

        backend = ElasticsearchBackend.from_url(es_url, prefix=prefix)
        snapshot = None
    else:
        from uml_generator.search.memory_backend import InMemoryBackend

        backend = InMemoryBackend(prefix=prefix)
        snapshot = args.snapshot or (Path(os.environ["SEARCH_SNAPSHOT_PATH"]) if os.environ.get("SEARCH_SNAPSHOT_PATH") else None)
        if snapshot is None:
            parser.error("The memory backend needs --snapshot (or SEARCH_SNAPSHOT_PATH).")
        if snapshot.is_file():
            backend.load_snapshot(snapshot)

    try:
        if args.lexical_only:
            from uml_generator.search.embedding import default_embedding_model

            embedder = None
            model = HashingEmbedder().model_name if args.embedder == "hashing" else (
                args.embedding_model or default_embedding_model())
        else:
            embedder = HashingEmbedder() if args.embedder == "hashing" else RemoteSearchEmbedder.from_env(args.embedding_model)
            model = None
        result = build_index(backend, embedder, data_root=args.data_root, force=args.force, drop_old=not args.keep_old,
                             lexical_only=args.lexical_only, embedding_model=model)
        if snapshot is not None and result.created:
            backend.save_snapshot(snapshot)
    except Exception as exc:  # noqa: BLE001 - client errors quote endpoint hosts: never print them raw
        from uml_generator.env import redact

        print(f"build_search_index failed: {type(exc).__name__}: {redact(str(exc))}", file=sys.stderr)
        return 1

    print(json.dumps({"created": result.created, "backend": backend_name, "prefix": prefix, **result.info.to_dict()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
