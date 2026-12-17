# M1 — Prompting: Few-shot × CoT × RAG (generation service)

This page covers what M1 added to `uml_generator` and to the generation service.

## Configuration path

```
GenerationRequest ──constraints.validate_or_raise──▶ resolved request
                  ──leak filter (exclude_item_ids)──▶
                  ──config_mapping.to_model_config──▶ ModelConfig        (ICSA fields, unchanged)
                  ──config_mapping.to_prompting_options──▶ PromptingOptions (M1 fields)
                  ──GenerationExecutor.prepare_prompt / stream(config, options)
```

`PromptingOptions` (`domains/models.py`) sits **beside** `ModelConfig`, not inside it. `ModelConfig` is
written to `experiment.json` with `dataclasses.asdict` and embedded in `EvaluationConfig`. That config's
`stable_json` is the evaluation-completion key, so even a new `None` field would change the keys of stored
evaluations. Executors take `options=None`, which gives the ICSA behaviour. The CLI and the ICSA grids
are unchanged.

## Prompting matrix (PLAN §3.4)

| Mode | Selection | Placement (chat) | Text format |
|---|---|---|---|
| Few-shot | `StaticFewShotSelector` (ICSA random, same dataset) | user/assistant turns | blocks (ICSA) |
| CoT | none | the system prompt adds "At the end of your reasoning, state explicitly the final diagram…" (not repeated in agentic mode); native thinking via `chat_template_kwargs.enable_thinking` | rejected (`cot_requires_chat`, 422) |
| RAG | `ExampleRetriever` top `rag.k` (lexical/semantic) | user/assistant turns, same as Few-shot + RAG (byte-identical with the same k) | blocks |
| Few-shot + CoT | random | **system message** examples block (in the first user message when there is no system prompt) | n/a |
| Few-shot + RAG | `RetrievalFewShotSelector`, **few-shot k** examples | user/assistant turns | blocks |
| Few-shot + RAG + CoT | `RetrievalFewShotSelector` | system message | n/a |
| RAG + CoT | `ExampleReference` top `rag.k` (lexical/semantic) | system message, same as Few-shot + CoT (byte-identical to Few-shot + RAG + CoT with the same k); few-shot stays off | n/a |

The layout follows the prompting technique, not how the examples were picked: without CoT, few-shot
examples are user/assistant turns (blocks in the text format); with CoT, examples without a
reasoning trace are compacted into the system message (an example answer without reasoning would
contradict the reasoning expected for the target), whether they come from few-shot or RAG. Until
2026-12-07 RAG alone used a separate layout (one user message with a "These are reference systems
similar to…" block before the spec); that block, its `reference_systems` macro and the `rag_examples`
template variable were removed.

Agentic mode (M4) is not a row of this matrix: it **replaces** few-shot, RAG and CoT (see below).

### Allowed combinations (`domains/constraints.py`)

The constraints are the single source of truth (`GET /v1/capabilities` serves them as `rules`; the
frontend mirrors them in `src/lib/config/constraints.ts`). A **violation** rejects the request (422), a
**coercion** changes it and is reported as an `Adjustment` in the `resolved` status event.

| Combination | Outcome | Rule |
|---|---|---|
| Few-shot, RAG, CoT in any combination | allowed (RAG + CoT: examples in the system message, see above) | — |
| Few-shot with k = 0 | few-shot off | `few_shot_k_zero` (C) |
| Few-shot selection ≠ RAG mode | random without RAG, the RAG mode with RAG | `few_shot_selection_follows_rag` (C) |
| Agentic + few-shot / RAG / CoT | each of them turned off: the agent searches the dataset itself with its MCP tools | `agentic_excludes_prompting` (C) |
| Agentic, thinking | implicit: the loop alternates native thinking and tool calls when the model has `supports_thinking` (`agentic.thinking` = null resolves to it); forcing it on for a model without thinking is rejected | `agentic_thinking_requires_thinking` (V) |
| CoT on a model without native thinking | rejected (no prompt-level fallback) | `cot_requires_thinking` (V) |
| CoT or agentic with the text format | rejected | `cot_requires_chat`, `agentic_requires_chat` (V) |
| Agentic on a model without tools | rejected | `agentic_requires_tools` (V) |
| Text-only (`-pt`) model with system prompt, CoT or agentic | rejected | `text_only_model` (V) |
| GCD on a non-llama.cpp model or one without GCD | rejected (API models use grammar prompting) | `gcd_requires_llamacpp` (V) |
| GCD + CoT, GCD + agentic | rejected (the grammar constrains the output from the first token) | `gcd_not_with_cot`, `gcd_not_with_agentic` (V) |
| Grammar prompting | allowed with everything | — |

Coercions run in this order: agentic exclusion (before the CoT checks, so an agentic request with CoT on a
model without thinking is not rejected for CoT), then k = 0 ⇒ off, selection. (`rag_cot_forces_few_shot`,
which turned RAG + CoT into Few-shot + RAG + CoT, was removed on 2026-12-07: RAG + CoT now renders the
same layout directly, with rag.k examples and without touching the few-shot settings.)

Reasoning-trace exception: when a few-shot example carries `ExampleReference.reasoning`, the examples stay
user/assistant turns under CoT. The assistant turn is then `<think>\n{trace}\n</think>\n\n```plantuml…`.
No dataset item has traces yet, so this only hooks the layout in.

Templates: the new variables `cot` and `examples_in_system`, and the macros
`final_diagram_reminder`, `examples_block` and `example_systems` in `base.jinja`,
are only used inside conditionals. With everything off, prompts are byte-identical to `dev-icsa`
(`tests/prompt_golden_test.py`, plus `tests/m1_prompt_matrix_test.py::test_options_with_everything_off_*`).
The goldens for every matrix row are in `tests/golden/prompts_m1/`. Regenerate them with
`PYTHONPATH=src python tests/golden/make_m1_prompt_goldens.py` and review the diff.

Free text: `ModelConfig.dataset_item == ""` together with `PromptingOptions.specification` gives an ad-hoc
item (`free_text_item`). Random few-shot then draws from all datasets, or from `few_shot.datasets` if
set. With a `source_item_id`, the request's specification text replaces the item's text, and the item
is still excluded.

## Retrieval (`prompts/retrieval.py`)

```python
class ExampleRetriever(Protocol):
    def retrieve(self, query_text: str, *, k: int, mode: Literal["lexical", "semantic"],
                 datasets: list[str] | None = None,
                 exclude_item_ids: set[str] | frozenset[str] = frozenset(),
                 target: Literal["spec", "diagram"] = "spec") -> list[RetrievedExample]: ...

@dataclass(frozen=True)
class RetrievedExample:
    item_id: str; diagram_id: str; score: float; specification: str; diagram: str
```

Every implementation must return at most `k` hits, best first, one per item, from `datasets` only
(`None` = all), never an excluded item, and `base` diagrams only. An optional `index_version: str`
attribute is copied into the record.

- `InProcessExampleRetriever`: self-contained BM25 (`prompts/text_index.py`, k1 = 1.2, b = 0.75, small
  stop-word list) or semantic retrieval through `RemoteEmbeddingClient`. Semantic queries use
  `embed_query`; the corpus is embedded once with `encode` and is also kept in the persistent vector
  cache. The model is `RETRIEVAL_EMBEDDING_MODEL`, else the catalog's default embedding model. For SE II
  items the corpus uses the first base diagram (`v0_base`), so the same input always gives the same
  prompt.
- `HttpExampleRetriever`: the search service (M2), the **only** HTTP search client (M1's and M2's clients
  were merged here; `uml_generator.search.client` re-exports it). M0 search contract
  (`POST /v1/search/{specifications|diagrams}/from-text` with `exclude_item_ids`/`datasets`, then
  `GET /v1/items/{id}`); pages until `k` examples, one per item, base diagrams only (diagram hits use the
  matched base diagram, spec hits `v0_base`), `target="diagram"` forced to semantic, item details cached
  per index version, `index_version` / `last_index_version` of the last page. Errors raise
  `SearchServiceError` with the HTTP status only (no URL). Tested against the real search app over
  TestClient (`tests/m2_search_api_test.py::test_single_client_against_the_search_app`).
- `get_example_retriever()`: returns the HTTP retriever when `SEARCH_SERVICE_URL` is set, else the
  in-process one.

## Leak filter (`prompts/leak_filter.py`)

`exclude_item_ids = {source_item_id} ∪ near_duplicates(spec) ∪ client ids`. A near-duplicate is a dataset
item whose specification contains at least τ = **0.3** of the input's word 3-grams. Inputs with fewer
than 8 three-grams are never flagged.

The threshold was measured on the 17 dataset specifications:

| Case | Share of 3-grams |
|---|---|
| Distinct dataset items | at most 0.054 |
| Spec with 10% of its words replaced | 0.65 to 0.77 |
| First half of a spec | 0.63 to 0.78 |

The result is stored in `GenerationRecord.excluded_item_ids` and in `config.exclude_item_ids`.

## Generation service (`services/generation/`)

- `POST /v1/generate`: constraints (422 `ConstraintViolationResponse`), leak filter, then generation.
  `cot_requires_chat` is one of the constraints (`domains/constraints.py`). `source_item_known` (unknown
  `source_item_id`) is listed in `RULES` but checked here, because it needs the dataset store.
  - Default response: a JSON `GenerationRecord`. Model errors return 502, and a host without a client
    returns 503.
  - With `Accept: text/event-stream`: an SSE stream.
- `POST /v1/suggest-name`: `{specification, model?}` → `{name}`. It makes one short call with thinking
  off (default: the catalog's generation model) and cleans up the answer (first line; quotes, markdown
  and `Title:` removed). Failures: 422 for an unknown model, 502 for a model failure, 503 when no model
  or client is available.
- `engine.py`: `GenerationEngine.resolve / run / collect / generate / suggest_name`. It reuses
  `GenerationService` (executors and provider registry) unchanged.

### SSE events (`domains/contracts/generation.py`, `GenerationEvent`)

Wire format:

```
id: <n>
event: <type>
data: {"type": "<type>", "data": {...}}
```

| type | data |
|---|---|
| `status` | `stage`: `resolved` (`config`, `adjustments`, `excluded_item_ids`), `examples` (`examples`, `excluded_item_ids`), `prompt` (`messages`, `prompt_text`) or `generating`; plus `message` |
| `delta` | `channel` (`thinking` / `output`), `content`: text as the model generates it, coalesced (≤ 1 event per 0.1 s per channel). A live preview only: the `thinking` / `output` events and the `record` that follow are authoritative. llama.cpp chat generations, direct and every turn of the agent loop (`LlamaServerClient(stream_tokens=True)`, on in the services; tool calls are rebuilt from the streamed fragments); closing the stream closes the model request, so llama-server stops generating. The ICSA runs keep the blocking calls |
| `thinking` | `content`, `kind?`, `timestamp?` |
| `tool_call` | `content: {id, name, parameters}`, `kind?`, `timestamp?` |
| `tool_result` | `content: {callId, name, success, response}`, `kind?`, `timestamp?`; with the MCP tools `response` is structured: `kind` = `search_results` (`hits`), `evaluation` (`results`) or `metrics` (see `m4_mcp.md`) |
| `output` | `content`, `kind: result \| intermediate`, `best_effort`, `source?`, `duration?`, `timestamp?` |
| `record` | `record: GenerationRecord` (terminal) |
| `error` | `error_type`, `message`, `detail?`, `status_code?` (terminal) |

Every stream ends with exactly one `record` or `error` event (an unexpected failure while building the
record gives an `error` with `status_code` 500). Error messages are redacted: URLs, `host='…'`
fragments and the values of `*_URL`/`*_KEY`/`*_TOKEN` env variables are removed. Validation errors are still returned as
HTTP 422 before the stream starts.

Compatibility with the legacy NDJSON stream (`api/app.py`, `frontend/.../generation-stream.ts`):

- Same parts: the `{type, data}` envelope, and the `data` fields of `thinking`, `tool_call`,
  `tool_result`, `output` and `error`.
- Changed:
  - `messages` became `status` with `stage = "prompt"`;
  - `metadata` and `done` became the terminal `record`;
  - the transport is SSE instead of NDJSON.
- The frontend reducer ignores unknown types, but `parseGenerationStreamLogText` throws on them. M6 has
  to add `status` and `record`.

Thinking currently arrives as one event after the model call: the llama-server client wraps the
non-streaming call. Token streaming would need client changes, which are outside M1.

### Agentic mode (M4)

Agentic generation calls the MCP tools of the `mcp` service (`search_specifications`, `search_diagrams`,
`evaluate_diagram`, `list_metrics`) through `inference/mcp_tool_provider.McpToolProvider`, which has the
same `tool_specs()` / `execute()` interface as the in-process `DiagramToolProvider`. The generation
service sends a hidden context in the MCP request `_meta` (excluded items = `excluded_item_ids`, the target
specification, the record id as session id, `agentic.metrics`), so it never appears in the tool schemas.
`AGENTIC_TOOL_BACKEND=mcp|inprocess` selects the backend (the service only accepts `mcp`, via
`MCP_SERVICE_URL`, and refuses `inprocess` at startup; offline CLI runs default to in-process, with a
warning that those tools compare against the target's own diagram). The agentic branch of `base.jinja` describes the tools; prompts
with agentic mode off are unchanged. Details: `m4_mcp.md`.

### Record contents

Every field of the record is filled:

- `config`: the resolved request, with exclusions
- `adjustments`
- `rendered_prompt`: messages or text, plus the grammar when GCD is on
- `examples`: `item_id`, `diagram_id`, `score`, `selector`, `role` (`few_shot`/`rag`), `rank`, and
  `seed` (the derived sampling seed, random selection only)
- `excluded_item_ids`
- `trace`
- `diagram`: thinking stripped, last fenced PlantUML block
- `raw_output`, `best_effort`, `stop_reason`
- `generation_info`: **without `base_url`**, because records reach browsers and the database
- `timings`: total, time to first event, retrieval
- `token_usage`
- `code_version`: `COMPOGEN_CODE_VERSION`, else `git rev-parse HEAD`
- `template_hashes`: sha256 of the template, `base.jinja` and the grammar
- `index_version`

### Environment variables (new)

| Variable | Meaning |
|---|---|
| `SEARCH_SERVICE_URL` | Use the search service for retrieval. Unset: in-process. |
| `RETRIEVAL_EMBEDDING_MODEL` | Embedding model for in-process semantic retrieval. Default: the catalog's embedding default. |
| `COMPOGEN_CODE_VERSION` | Code version stored in records (set it in Docker images, which have no git). |
| `AGENTIC_TOOL_BACKEND`, `MCP_SERVICE_URL` | Agentic tools: `mcp` (the service default and only accepted value, endpoint `MCP_SERVICE_URL`) or `inprocess` (offline CLI only; refused by the services, M4). |

## Tests

| File | Covers |
|---|---|
| `tests/m1_prompt_matrix_test.py` | goldens, ICSA identity with options, layout invariants, reasoning-trace exception, free text |
| `tests/m1_retrieval_test.py` | BM25, semantic retrieval with a mocked embedder, HTTP seam, selectors, leak filter |
| `tests/m1_generation_service_test.py` | JSON/SSE/suggest-name with a mocked inference client, error mapping |
| `tests/m1_live_generation_test.py` | opt-in (`COMPOGEN_LIVE_TESTS=1`): FS + RAG + CoT with `qwen3.5-9b` |
