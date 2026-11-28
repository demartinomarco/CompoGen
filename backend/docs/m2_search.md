# Search / IR service (M2)

Search over the **public datasets** (`resources/data`): dataset specifications and their **base**
diagrams. Perturbed variants (`rename`, `shuffle`, `shuffle_rename`, LiSSA `details`) are never indexed.

Code: `src/uml_generator/search/` (core), `src/uml_generator/services/search/app.py` (FastAPI),
`src/uml_generator/tools/build_search_index/` (indexer CLI). Contracts: `domains/contracts/search.py`.

## Quick start

```bash
cd backend
# Elasticsearch 8 (single node, security off), then build the index (embeddings from LLAMA_CPP_BASE_URL)
export ELASTICSEARCH_URL=http://localhost:9200
python -m uml_generator.tools.build_search_index          # idempotent; --force rebuilds
uvicorn uml_generator.services.search.app:app --port 8003

# Without Elasticsearch: an in-memory index saved as a JSON snapshot
python -m uml_generator.tools.build_search_index --backend memory --snapshot search_index.json
SEARCH_SNAPSHOT_PATH=search_index.json uvicorn uml_generator.services.search.app:app
# Fully offline (no embedding endpoint): --embedder hashing (bag-of-words hashing vectors; for tests)
# No embeddings at all (lexical modes only): --lexical-only
```

The prebuild is optional: the service checks the index at startup and builds it itself (below).

## Index build at startup

On startup (`search/autoindex.py`, `IndexBuilder`, started by the app's startup hook) the active index
(Elasticsearch alias, or the in-memory snapshot) is compared with the expected version for the current
data: dataset version (`storage/dataset_version.py`, the same hash the calibration registry uses) +
embedding model + schema + documents.

- **Up to date** → `ready`, nothing is built.
- **Missing or stale** → full build in a **background thread** (about 7 s with the remote embedder). While
  it runs `/health` answers 200 with `{"status": "indexing", "details": {...}}` (containers stay healthy).
  With no index yet, search and item routes answer 503 ("The search index is being built"); a stale index
  keeps answering until the new version is activated (alias switch), as with the CLI.
- **Embedder unreachable** (endpoint not configured, refused, failing) → a **lexical-only** index of the
  current data (same documents, no embeddings, version `<full version>-lex`, `dims` 0, `lexical_only`
  true). Lexical modes and item details work; semantic and structural modes answer 503 "Embeddings
  unavailable ...". The full build is retried every `SEARCH_INDEX_RETRY_SECONDS` (default 600) until it
  succeeds, then the aliases are switched and the lexical version dropped. `/health`: `lexical-only`,
  with `message` and `next_retry_in_s`.
- **Other failures** (e.g. Elasticsearch down) → `/health` `error` (still 200), same periodic retry.
- In-memory backend with `SEARCH_SNAPSHOT_PATH`: the built index is written to the snapshot.
- `SEARCH_AUTO_INDEX=0` disables the startup build (then use `build_search_index`). The first-request
  build of earlier versions is gone.

`/health` statuses: `ok`, `indexing`, `lexical-only`, `error`, `no-index` (auto-index off and no index);
`details` has `state`, `index_version`, `lexical_only`, `embedding_model`, `started_at`, `message`.
Messages contain the exception type and a redacted text only (`uml_generator.env.redact`): no endpoint hosts.

If the compose `init-search` prebuild and the service's startup build run at the same moment on an empty
Elasticsearch, both write the same version (same documents); one of them may fail (Elasticsearch runs with
`action.auto_create_index=false`, so a racing write can't leave an unmapped index) and is safe to re-run; a
failed startup build retries after `SEARCH_INDEX_RETRY_SECONDS` and then finds the index up to date.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `ELASTICSEARCH_URL` | unset | Elasticsearch backend; unset = in-memory backend |
| `SEARCH_INDEX_PREFIX` | `compogen` | index / alias prefix |
| `SEARCH_SNAPSHOT_PATH` | unset | in-memory backend: JSON snapshot to load (indexer: to write) |
| `SEARCH_AUTO_INDEX` | `1` | check the index at startup and build it in the background if missing or stale |
| `SEARCH_INDEX_RETRY_SECONDS` | `600` | retry interval of the full build after a lexical-only fallback or a failure |
| `SEARCH_EMBEDDING_MODEL` | `DEFAULT_EMBEDDING_MODEL` or `embeddinggemma-2` | model used when building an index |
| `SEARCH_STRUCTURAL_CANDIDATES` | `10` | kNN candidates re-ranked in structural mode |
| `SEARCH_STRUCTURAL_STEPS` | `500` | graph-matching optimisation steps (the metric uses 5000) |
| `SEARCH_STRUCTURAL_TIMEOUT_S` | `30` | time budget of one structural re-rank |
| `SEARCH_STRUCTURAL_WORKERS` | `4` | worker processes for the re-rank (`0` = in-process) |
| `SEARCH_STRUCTURAL_MAX_BACKLOG` | `40` | timed-out pairs keep scoring in the background (to fill the cache) only while fewer than this many are outstanding; beyond it the not-yet-started ones are cancelled |
| `SEARCH_SERVICE_URL` | `http://search:8000` | base URL used by `HttpExampleRetriever` (generation service) |
| `EMBEDDING_CACHE_PATH` | unset | persistent SQLite cache of embedding vectors (shared with the metrics) |

Queries always embed with the model recorded in the index metadata, never with the current default.

## Index design

Two indices behind aliases, each version in its own indices:
`<prefix>-specs-<version>` / `<prefix>-diagrams-<version>`, aliases `<prefix>-specs` / `<prefix>-diagrams`.

**specs** (one document per dataset item)

| Field | ES type | Content |
|---|---|---|
| `id`, `item_id` | keyword | `<dataset>_<item>` |
| `dataset`, `item`, `domain` | keyword | dataset, item folder, application domain (`overview.csv`) |
| `source` | keyword | `dataset` (`user` reserved for users' saved diagrams) |
| `title` | text (english) + `title.raw` keyword | derived title (below) |
| `text` | text (english) | the specification (BM25, highlighting) |
| `alternatives` | keyword | the item's base diagram ids (`v0_base`, `v1_base`) |
| `embedding` | dense_vector (cosine) | the whole specification, embedded as a document |
| `windows` | object, not indexed | 2-sentence windows (stride 1) with embeddings (semantic snippets) |

**diagrams** (one document per base diagram)

| Field | ES type | Content |
|---|---|---|
| `id` | keyword | `<item_id>/<diagram_id>` |
| `item_id`, `diagram_id`, `dataset`, `item`, `tag` (`base`), `source` | keyword | |
| `index` | integer | diagram version `NN` |
| `title` | text | the item's title |
| `architectural_style` | keyword | from `overview.csv` |
| `alternatives` | keyword | the item's base diagram ids |
| `puml` | text, not indexed | PlantUML source |
| `components`, `interfaces` | keyword | element names |
| `text_repr` | text (english) | `Components: Web Client; ... Interfaces: Login; ...` (names split into words) |
| `embedding` | dense_vector (cosine) | the PlantUML source embedded as a document (as the embedding metrics do) |
| `graph` | object, not indexed | `node_names`, `node_types`, `adjacency` (parser graph) and raw `node_embeddings` |

The `IndexInfo` (`version`, `embedding_model`, `dims`, `schema_version`, `built_at`, `fingerprint`, `counts`,
`lexical_only`, `dataset_version`)
is stored in the `_meta` of the specs mapping (in-memory: in the snapshot). Every `SearchPage` reports
`index_version` and `embedding_model`, so stored generation records can cite the exact index.

**Versioning / idempotency.** `version = s<schema>-<sha256[:12]>` over the schema version, the
embedding model, the dataset version and the documents (ids, titles, texts, PlantUML, overview metadata);
a lexical-only index appends `-lex`. If the alias already points at that
version the indexer does nothing. Otherwise it writes new indices, switches both aliases in one
`update_aliases` call, and deletes the older versions (`--keep-old` keeps them).

**Titles.** The datasets have no titles; `search/titles.py` derives one deterministically: (1) the first
CamelCase system name in the first two sentences (`VirtualBookClub`, `PubCoReader`); (2) `<Name> is a ...`
(`Copilot`); (3) `The application is a <description> designed/that/...` (LiSSA: `Web-based online store`);
(4) otherwise the first sentence (without `Consider the following problem:`), cut at about 70 characters.
Diagram hits use `<title> — <architectural style>` (or `<title> (<diagram_id>)` without a style).

## Endpoints

All search routes take `SearchQuery` (`query`, `mode`, `datasets` = all by default, `exclude_item_ids`,
`page` from 1, `page_size` = 10, `with_snippets` = true) and return a `SearchPage`
(`hits`, `total`, `page`, `page_size`, `index_version`, `embedding_model`, `warnings`).

| Route | Modes (default first) | How |
|---|---|---|
| `POST /v1/search/specifications/from-text` | `lexical`, `semantic` | BM25 (`title^2`, `text`, english analyser) / query embedding vs spec embeddings |
| `POST /v1/search/specifications/from-diagram` | `semantic` | diagram embedded as a document vs spec embeddings (space of the intrinsic embedding metric) |
| `POST /v1/search/diagrams/from-diagram` | `semantic`, `structural` | diagram vs diagram embeddings (space of the extrinsic metric) / top-N kNN candidates re-ranked by graph similarity |
| `POST /v1/search/diagrams/from-text` | `semantic` | query embedding vs diagram embeddings |
| `POST /v1/search` | as above | generic body with `target` and `query_type` |
| `GET /v1/items/{item_id}` | | spec + all base diagram alternatives (`ItemDetail`) |

Errors: 422 (mode not allowed for the combination; structural query that does not parse), 404 (unknown
item), 503 (no index, Elasticsearch unreachable, embedding endpoint missing or failing).

Scores: lexical = BM25 score; semantic = cosine similarity; structural = graph similarity in [0, 1].
Semantic modes score every document in scope, so `total` = documents matching the filters; structural
`total` = number of re-ranked candidates.

Text queries are embedded with `RemoteEmbeddingClient.embed_query` (the model family's retrieval
instruction where it has one, i.e. Qwen3-Embedding; `embeddinggemma-2` gets the plain text). Diagram queries
and all documents are embedded as plain documents, like the ICSA metrics.

Semantic search in Elasticsearch is exact (`script_score` with `cosineSimilarity` over the filtered
documents): with 17 specifications and 30 diagrams brute force is cheap, exact, and gives a `total` that is
stable across pages. The `dense_vector` fields are indexed (HNSW, cosine), so switching to approximate
`knn` is a query change if the corpus grows (e.g. with users' diagrams).

## Snippets

Snippets are HTML-safe: the text is escaped and matches are wrapped in `<mark>` tags.

- **Lexical**: Elasticsearch highlighting of `text` (unified highlighter, 2 fragments of about 100
  characters, `html` encoder). The in-memory backend picks the 2 sentences with the most distinct query
  terms and marks the matching words (light stemming instead of Porter).
- **Semantic spec hits**: the 2-sentence window whose (precomputed) embedding is closest to the query
  vector.
- **Diagram hits**: component and interface names, matched names first and marked:
  - diagram query (semantic): names equal to a query element after normalisation (`Getter_Setter_I` ~
    `Getter Setter`);
  - text query: names sharing a word with the query, otherwise the 3 elements whose name embedding is
    closest to the query;
  - structural: the node pairs of the graph alignment, shown as `Hit Name ↔ Query Name` when they differ.

## Structural re-rank: accuracy / latency trade-off

Structural mode re-scores the top `SEARCH_STRUCTURAL_CANDIDATES` semantic hits with the ICSA structural
metric: `GraphSimilarityMask` (centred node-name embeddings) + `GraphSimilarity` (isographs two-sided
partial matching, harmonic mean of the matched fractions; query = candidate, indexed diagram = reference).
The only change is the number of optimisation steps (a subclass overrides `MATCHING_CONFIG["steps"]`; the
metric code is untouched).

Measured on this machine (CPU, 24 threads), `embeddinggemma-2`, 30 base diagrams:

- one pair, single process: 5000 steps 22.9 s, 1000 steps 4.3 s, 500 steps 2.3-2.8 s, 300 steps 1.4 s,
  100 steps 0.5 s (about 4.5 ms per step; torch threads make no difference for these small matrices);
- agreement with the full 5000-step score over 10 queries x 10 candidates (Spearman / Kendall per query,
  top-1 agreement, top-3 overlap, mean absolute score difference):

| steps | Spearman | Kendall | top-1 | top-3 overlap | MAE |
|---|---|---|---|---|---|
| semantic order only | 0.23 | 0.18 | 1/10 | 0.50 | — |
| 100 | 0.40 | 0.30 | 2/10 | 0.43 | 0.104 |
| 200 | 0.38 | 0.27 | 3/10 | 0.40 | 0.115 |
| 300 | 0.50 | 0.39 | 2/10 | 0.53 | 0.111 |
| **500 (default)** | **0.58** | **0.46** | 2/10 | **0.60** | 0.107 |
| 1000 | 0.63 | 0.49 | 5/10 | 0.57 | 0.096 |
| 5000 (metric) | 1 | 1 | 10/10 | 1 | 0 |

- request latency, structural mode, 10 candidates (Elasticsearch backend, warm embedding cache):


  | workers | steps | first query (cold pool: process spawn + torch import) | warm queries | cached |
  |---|---|---|---|---|
  | **4** | **500** | 9.3 s | 6.5-7.9 s | ~50 ms |
  | 4 | 1000 | 16.8 s | 13.5-15.4 s | ~50 ms |
  | 10 | 500 | 7.3 s | 4.3-4.6 s | ~65 ms |
  | 10 | 1000 | 11.8 s | 8.6-9.4 s | ~50 ms |

  (Parallel pairs slow each other down: with 20 concurrent workers a 5000-step pair took about 80 s
  instead of 23 s, so the speed-up is well below the worker count.)

**Choice:** 10 candidates, 500 steps, 4 worker processes, 30 s budget. The ranking at 500 steps is
clearly closer to the metric than the semantic order (Spearman 0.58 vs 0.23) at about a ninth of the cost
per pair; 1000 steps improves top-1 agreement but doubles the latency. The scores are an approximation of
the structural metric and must not be compared with its calibrated threshold (0.483): reports should use
the evaluation service. Pair scores are cached (LRU, 4096 entries) per (query graph, candidate,
index version, steps), so repeated or paged queries are instant; pairs that miss the time budget keep
running in the background and fill the cache. Raise `SEARCH_STRUCTURAL_STEPS` / `_WORKERS` on a bigger
machine.

## Retriever client (generation service, M1)

There is one HTTP client: `uml_generator.prompts.retrieval.HttpExampleRetriever`, M1's `ExampleRetriever`
implementation (`uml_generator.search.client` re-exports it under the same name):

```python
retriever = HttpExampleRetriever(base_url=None, *, target="spec", timeout=30.0)  # SEARCH_SERVICE_URL
retriever.retrieve(query_text, *, k, mode="lexical" | "semantic", datasets=None, exclude_item_ids=(),
                   target=None | "spec" | "diagram")   # "specifications" / "diagrams" accepted too
    -> list[RetrievedExample(item_id, diagram_id, score, specification, diagram)]
```

`POST .../from-text`, then `GET /v1/items/{id}` (cached per index version). One example per item; more
pages are fetched when exclusions or repeated items thin out a page. With `target="spec"` the example
diagram is the item's first base diagram (`v0_base`); with `target="diagram"` (forced to semantic: the
route is semantic only) the matched base diagram of each item (`diagram_id` of the hit, or the hit id
`<item_id>/<diagram_id>`). `retriever.index_version` (alias `last_index_version`) holds the index version
of the last call (stored in generation records). Exclusions and the dataset filter are enforced by the
service and checked again by the client. HTTP errors raise `SearchServiceError` (status only, no URL).
`get_example_retriever()` returns it when `SEARCH_SERVICE_URL` is set.

## Tests

- `tests/m2_search_autoindex_test.py`: startup build, `indexing` state, lexical-only fallback with an
  embedder that fails then succeeds, alias swap, snapshot, `SEARCH_AUTO_INDEX=0`.
- `tests/m2_search_index_test.py`, `tests/m2_search_api_test.py`: in-memory backend + hashing embedder
  (modes, filters, exclusion, pages of 10, snippets, only base diagrams, item detail, structural re-rank,
  cache and time budget, error codes, the retriever client, the CLI).
- `tests/m2_search_es_test.py` (opt-in): `COMPOGEN_ES_TESTS=1 ELASTICSEARCH_URL=http://localhost:9200`.
- `tests/m2_search_live_test.py` (opt-in): `COMPOGEN_LIVE_TESTS=1` (owner's embedding endpoint).
