# M4: MCP server and agentic rework

## Layout

| Path | Role |
|---|---|
| `domains/contracts/agent.py` | Tool catalogue (`AGENT_TOOLS`), `AGENT_METRICS`, `AgentHiddenContext`, `HIDDEN_CONTEXT_META_KEY` |
| `services/mcp/app.py` | `FastMCP` server, mounted in the FastAPI service app (`/mcp`, `/health` kept) |
| `services/mcp/tools.py` | Tool implementations: HTTP calls to the search and evaluation services, compact outputs, leak enforcement |
| `inference/mcp_tool_provider.py` | `McpToolProvider` (MCP client adapter), `tool_provider_from_env` |
| `inference/diagram_tools/` | In-process tools (offline CLI runs). The stale `inference/diagram_tools.py` module was deleted |

SDK: `mcp==1.30.0` (`requirements/mcp.txt`; `generation.txt` repeats the pin for the client). mcp 2.x needs
starlette ≥ 1, which `fastapi~=0.115` does not allow.

## Transport

Streamable HTTP, **stateless** with JSON responses (`stateless_http=True`, `json_response=True`). Each tool
call is an independent `POST /mcp` request, so no MCP session state is kept between calls. The Starlette app of
`FastMCP.streamable_http_app()` is mounted at `/` after the FastAPI routes, and the session manager runs in
the FastAPI lifespan. `create_app()` builds a new app (and server) on each call, because a session manager
can only run once. DNS-rebinding protection is off: the service is only reachable on the internal network.
Set `MCP_ALLOWED_HOSTS=host:port,...` to turn it on.

## Tools

The schemas are generated from the signatures. The hidden fields are never parameters, and `ctx` is
excluded.

| Tool | Arguments | Result (`ok: true`) |
|---|---|---|
| `search_specifications` | `query`, `mode` = `lexical` (default) \| `semantic`, `datasets?`, `k` = 3 (1–10) | `kind: search_results`, `hits: [{item_id, dataset, title, score, specification (≤1200 chars), diagram_id, diagram (≤2500 chars)}]` |
| `search_diagrams` | exactly one of `query_text` / `query_diagram`, `mode` = `semantic` (default) \| `structural` (diagram queries only), `datasets?`, `k` | `kind: search_results`, `hits: [{item_id, diagram_id, dataset, title, score, diagram}]` |
| `evaluate_diagram` | `diagram` (markdown fences are stripped), `metrics?` (ids). No reference argument | `kind: evaluation`, `results: [{metric, status, value?, threshold?, passed?, calibration?, note?, heuristics?}]`, `reference?: "user"`, `ignored_metrics?: [{metric, reason}]` |
| `list_metrics` | none | `kind: metrics`, `metrics: [{id, name, mode, needs_reference, default, description}]` |

Scores are rounded to 3 decimals and long text is truncated with a `…[truncated, N more chars]` marker.
Handled failures (service not configured, unreachable, timeout, HTTP error, invalid mode) return
`{ok: false, error}` with the error text redacted (`env.redact`: no URLs or secrets). Invalid arguments
(schema validation) come back as MCP tool errors, and the adapter turns them into `{ok: false, error}`.
Search fetches item details with `GET /v1/items/{id}`. `list_metrics` falls back to the static registry
when the evaluation service is down. `evaluate_diagram` calls `POST /v1/evaluate`. With no `metrics` it runs
the default suite, or the allowed metrics when `agentic.metrics` is set. Its timeout is
`MCP_EVALUATION_TIMEOUT_SECONDS` (default 180 s; graph similarity with a reference takes about 15 s cold).
Extrinsic metrics run only against the **user's reference diagram** (`agentic.reference_diagram`, hidden
context). Without one they are listed in `ignored_metrics` with the reason "needs a reference diagram".

## Hidden context and leak prevention

The generation service, not the LLM, sends `AgentHiddenContext` as MCP request `_meta`
(`{"compogen/hidden_context": {...}}`):

- `exclude_item_ids`: the executor's `prepared.excluded_item_ids` (target item, leak-filter near
  duplicates, client exclusions);
- `specification`: the target specification, used by `evaluate_diagram` for the intrinsic metrics;
- `session_id`: the generation record id (`engine.py`), forwarded to the services as `X-CompoGen-Session`;
- `allowed_metrics`: `agentic.metrics` from the request (`PromptingOptions.agentic_metrics`);
- `reference_diagram`: the optional user reference `agentic.reference_diagram` (≤ 50,000 characters, the
  evaluation service limit; `PromptingOptions.agentic_reference_diagram` →
  `DiagramToolContext.user_reference_diagram`). Never the target's own diagram.

How it is enforced:

1. **Schema.** None of these fields is a tool parameter.
2. **Adapter.** `McpToolProvider.execute` forwards only the arguments in the tool's schema, so an LLM-supplied
   `exclude_item_ids: []` is dropped. FastMCP ignores extra arguments as well.
3. **Server.** The excluded ids are sent to the search service, and the server also filters them out of
   its hits. `evaluate_diagram` accepts no dataset reference at all (no `reference_item_id`): extrinsic
   metrics compare only against the user's reference from the hidden context, so neither the target's
   expert diagram nor any other dataset diagram is a reference. Requested metrics outside
   `allowed_metrics`, unknown ids and extrinsic metrics without a user reference are listed in
   `ignored_metrics` with a reason.

## Executor

`AgenticGenerationExecutor.tool_provider` is any object with `tool_specs(enabled_tools)` and
`execute(tool_name, arguments, context, call_id)`. `DiagramToolContext` gained the fields
`exclude_item_ids`, `session_id`, `allowed_metrics` and `user_reference_diagram`.

- `McpToolProvider`:
  - caches `list_tools` for 5 minutes;
  - simplifies the schemas for the providers (no `title`; `anyOf [X, null]` becomes `X`);
  - runs each async MCP call with `asyncio.run`, or in a helper thread when a loop is already running;
  - appends its own tool-use instructions to the last user message.
- `AGENTIC_TOOL_BACKEND`: `mcp` or `inprocess`.
  - Services: `GenerationService.create_default()` uses `mcp` (`MCP_SERVICE_URL`) and **refuses
    `inprocess`** (`RuntimeError`); the generation app checks it at startup (lifespan), so a misconfigured
    container fails fast with a clear error. The legacy gateway (`api/app.py`) builds the same service and
    fails the same way.
  - A bare executor (CLI) defaults to `inprocess`, which keeps the old `DiagramToolProvider` and needs the
    evaluation group. It logs a warning once: these tools compare against the target's own expert diagram
    (by design, for offline experiments), so they are not leak-safe.
- The provider tool loops (`inference/clients/*`) are unchanged. The output selection in
  `AgenticRunState.finish` (`agentic_tools.py`) picks the rule set: once an MCP tool is called,
  `select_mcp_agentic_output` (`inference/output_selection.py`): final answer if it contains a diagram
  (`final_answer`), else the last candidate whose `evaluate_diagram` result reported valid syntax
  (`last_valid_evaluated_candidate`), else the last candidate (`last_candidate`). In-process runs (and runs
  without tool calls) keep the original `select_generation_output`, including the `syntax_check` fallback.
- The chosen rule is a `status` event (`stage: "output_selected"`, `rule`) at the end of agentic runs and
  `GenerationRecord.output_rule`; the UI shows it under the agentic trace.
- SSE: event types are unchanged. `tool_result.response` is the structured tool result (`kind`, `hits` /
  `results` / `metrics`), which the UI can render.

## Prompt

Only the text inside `{% if agentic %}` in `base.jinja` changed (guideline 12, "Tool Usage"). It names only
the tools the agent actually gets: `AgenticGenerationExecutor` sets the template variable `agent_tools` from
the active provider's specs (after `agentic.tools`), passed to `component_guidelines(..., tools=agent_tools)`.
Search tools are described only when present, `evaluate_diagram` / `list_metrics` likewise, and other tools
(the in-process `syntax_check`, `all_checks`, ...) are listed by name. Without the variable (`None`) the MCP
tool set is assumed. `McpToolProvider.tool_use_instructions` follows the same rule. Agentic-off prompts are byte-identical to the ICSA goldens
(`tests/prompt_golden_test.py`).

## Capabilities and constraints

`GET /v1/capabilities` adds two fields (this closes frontend gap G4):

- `agent_tools: [{id, label, description}]`;
- `agent_metrics: [{id, needs_user_reference, note?}]`: the intrinsic metrics (`syntax`, `embedding_spec`,
  `llm_judge_spec`, `heuristics`) and the extrinsic ones (`needs_user_reference: true`, note "Available when
  the user provides a reference diagram."). These are the ones a user can allow for the agent.

New violation rule: `agentic_tools_known` (`agentic.tools` ⊆ the agent tool ids). The rules
`agentic_requires_tools` and `agentic_requires_chat` are unchanged.

## Containers

- `mcp` service:
  - built with `REQUIREMENT_GROUPS: mcp`;
  - env `SEARCH_SERVICE_URL=http://search:8000`, `EVALUATION_SERVICE_URL=http://evaluation:8000`,
    `MCP_EVALUATION_TIMEOUT_SECONDS`.
- `generation` service:
  - env `AGENTIC_TOOL_BACKEND` (default `mcp`) and `MCP_SERVICE_URL=http://mcp:8000/mcp` (from
    `x-backend-env`);
  - no evaluation group needed.

## Tests

- `tests/m4_mcp_test.py`:
  - tools against the real search app (dataset items, in-memory index) and the evaluation app (fake models)
    over `httpx.ASGITransport`, through the SDK's in-memory MCP session;
  - schemas have no hidden fields;
  - exclusion is enforced, also when the LLM sends an override and when the search service ignores the
    exclusion;
  - no dataset id is accepted as a reference; extrinsic metrics only with the user's reference; the
    reference reaches the tools only through the hidden context;
  - metric allow-list;
  - redacted errors;
  - `/health` + `/mcp` on the service app;
  - the adapter;
  - the generation service SSE run with a fake tool-calling LLM through the adapter;
  - streamable HTTP end to end (uvicorn on a free port);
  - `inference/diagram_tools.py` is gone.
- `tests/m4_reference_guard_test.py`: the reference guard (thresholds, copies / variants / edits rejected,
  other diagrams accepted, 422 in the generation service, reference dropped in the MCP server) and the leak
  audit of everything the LLM receives.
- `tests/remote_only_test.py`: the MCP modules are importable without the replication extra, and the
  generation and mcp apps import none of the evaluation-group modules (torch, codebleu, tree-sitter,
  isographs, scipy, sklearn, networkx).
- `tests/m4_live_test.py` (`COMPOGEN_LIVE_TESTS=1`): `evaluate_diagram` with the remote embedder. It skips
  off the KIT network.

## Decisions

### The LLM judge is off for the judge's few-shot items

The judge prompt (unchanged, ICSA) always contains three hardcoded few-shot examples, each with the specification
and expert diagram of a dataset item. When any excluded item of the generation is one of them, the judge would see
the expected answer, so `evaluate_diagram` does not request `llm_judge_spec` / `llm_judge_reference`; they are
listed in `ignored_metrics` with the generic reason "not available for this specification" (no hint about why or
which item). Other metrics run normally. The set comes from `evaluation_api.judge_few_shots.judge_few_shot_item_ids()`,
derived at runtime by matching the few-shot diagrams against the dataset store (cached); if it cannot be
determined the judge metrics are dropped (fail closed). The human-facing evaluation service and UI are unchanged.

### The agent compares only against user-provided diagrams

`evaluate_diagram` has no reference argument. Extrinsic metrics run only against the diagram the user attached
to the generation request (`agentic.reference_diagram`), which reaches the MCP server only through the hidden
context. Dataset diagrams are never an evaluation reference, neither the target's (that would leak the
expected answer) nor any other item's. Dataset retrieval (`search_*`) and evaluation references stay
separate: the agent can read similar systems for inspiration but cannot score against them. Without a user
reference the extrinsic metrics are listed in `ignored_metrics` with a reason. `GET /v1/capabilities`
`agent_metrics` marks them `needs_user_reference`.

### Output selection (fallback) with MCP

The orchestrator decides the final output (`select_mcp_agentic_output`):

1. the final answer, if it contains a diagram (`final_answer`);
2. otherwise the last candidate whose `evaluate_diagram` result reported valid syntax
   (`last_valid_evaluated_candidate`);
3. otherwise the last candidate (`last_candidate`).

Runs with the in-process tools keep the original rule, including the `syntax_check` fallback. The rule
that was used is recorded (`status` event `output_selected` with `rule`, `GenerationRecord.output_rule`) and
shown under the agentic trace in the UI.

### MCP without hidden context: fail-open

A tool call without `_meta` gets an empty `AgentHiddenContext`: nothing excluded, no specification, no user
reference, all metrics allowed. This is acceptable because:

- `/mcp` is internal: it is only reachable on the compose network and is not routed by the gateway or `web`;
- the generation service always sends the context (`McpToolProvider.execute`), so every agentic generation
  is covered;
- it keeps the tools usable by other MCP clients (for example an IDE agent pointed at the service during
  development), for which there is no target to protect.

Even without context, `evaluate_diagram` accepts no dataset reference, so it cannot score against an expert
diagram. **If `/mcp` is ever exposed**, make it fail-closed: have `services/mcp/app.py::hidden_context`
reject calls without `compogen/hidden_context` (for example behind an `MCP_REQUIRE_HIDDEN_CONTEXT=1` switch
that raises a tool error), add authentication in front of the endpoint (a shared secret header checked
by a middleware, or the gateway's session), and turn on DNS-rebinding protection (`MCP_ALLOWED_HOSTS`).

### In-process tool backend refused by the services

`AGENTIC_TOOL_BACKEND=inprocess` uses the old in-process tools, which compare candidates against the
target's own expert diagram by design. The generation service refuses it at startup with a clear error
(`require_service_tool_backend`); `GenerationService.create_default()` refuses it as well. The backend stays
available to offline CLI runs (ICSA-style experiments), which log a warning that these tools are not
leak-safe.

### Prompt and tools stay aligned

The agentic guideline in `base.jinja` (inside `{% if agentic %}` only) names only the tools the agent
actually gets, from the active provider's specs (`agent_tools`). In-process runs therefore do not mention
`search_*` or `evaluate_diagram`, and a run with `agentic.tools` restricted does not describe the missing
tools. The MCP tool-use instructions follow the same rule. Agentic-off prompts stay byte-identical to the
ICSA goldens.

### Guard on the user's reference diagram (no leaks)

`agentic.reference_diagram` must not be (a near-copy of) a diagram of an **excluded** item: the source item,
its leak-filter near-duplicates and the client exclusions, with **all** their stored variants (`base`,
`rename`, `shuffle`, `shuffle_rename`, `details`). `domains/reference_guard.py` flags a match when either
check fires:

1. **Text:** lowercase; drop markdown fences, `@startuml`/`@enduml`, `'` and `/' '/` comments and all
   whitespace; compare the sets of lines and of token 3-grams by containment (shared fraction of the smaller
   side, which must have ≥ 3 lines / ≥ 6 3-grams); the normalised relation pairs of the structural check
   (≥ 4) count as a third set, so a copy padded with invented relations is caught too. Match at **0.75**.
2. **Structure:** read the relations leniently (any line `A <arrow> B`: `[C]`, `() I`, `"N"`, bare words and
   aliases declared with `component "N" as A` / `interface "N" as A`; notes, skinparams, packages and other
   lines are skipped), normalise names (lowercase alphanumerics; interface markers `_I`, `I…`, `Interface`
   dropped) and keep unordered `{kind:name, kind:name}` pairs (direction, arrow style and relation type
   ignored). Reference nodes absent from the excluded diagram are then mapped to the excluded node of the
   same kind they share the most neighbours with (≥ 2, unique best on both sides, 3 rounds), so renamed
   components are re-anchored by their interfaces and vice versa. Jaccard of the pairs (≥ 2 each); match at
   **0.5**.

Thresholds come from the bundled data (109 diagrams, all variants, every pair of **different** items;
`tests/m4_reference_guard_test.py` re-measures them): the maximum text score is **0.48** (two exam editions of
the same course share interface lines; relation-pair containment alone: 0.22) and the maximum structural
score is **0.24** (0.125 before the neighbour mapping).

Where it runs:

- **Generation service** (`engine.resolve`, after the leak filter, agentic mode only: otherwise the reference is not used): a match rejects the request with **422**,
  violation `reference_matches_excluded_item` on `agentic.reference_diagram`, with a generic message that
  names no item or diagram. The reference is never forwarded.
- **MCP server** (defense in depth, `tools.user_reference`): the hidden reference is checked against the
  hidden `exclude_item_ids` before any evaluation call. A match, or a failing check (fail-closed), drops the
  reference: extrinsic metrics are then reported in `ignored_metrics` ("none is available"), and the agent is
  not told why.

Tests: exact copy, fenced copy, shuffled lines, the stored `rename` / `shuffle_rename` variants, whitespace /
comment / case changes, a lightly edited copy (one component renamed, one relation dropped, one added), an
unparsable copy and presenter edits (notes / skinparams, component aliases, swapped sides, other arrow styles,
`ILogin`-style interface names, every component renamed, a disguised copy padded with 30 invented
relations) are rejected; an unrelated diagram and the closest different item (another exam of the same
course) are accepted.

**Limitation:** both checks work on names, lines and neighbourhoods. A heavily rewritten copy evades them:
every component **and** every interface renamed (no anchor left), or about half of both renamed on diagrams
whose interfaces have few neighbours (measured: still caught on `se2_exams_20200904`, evaded on
`se2_exams_20230113` and `lissa_teastore`), or the architecture re-expressed in another notation (e.g. direct
component-to-component dependencies). The guard stops
accidental and lightly disguised reuse of the expert answer, not a determined user; the agent's reference is
the user's own input, and the user already has the specification.

### Leak audit of agent-facing outputs

What the LLM receives: the prompt messages, the tool specs and the tool results. Findings and fixes:

- `evaluate_diagram`: the heuristics' `expert_median` is no longer sent to the agent (the medians are computed
  over all expert diagrams, the target's included); the evaluation service and UI keep them. `details`
  (reference ids, per-reference scores, expert medians by dataset) were already never forwarded, only a short
  `note`. No dataset reference is accepted (see above), so nothing is computed against an excluded diagram.
- Search tools: excluded items (all variants: the index is per item) never appear, enforced server-side.
- `list_metrics`, tool descriptions, server instructions and error messages carry no hidden-context fields
  (excluded ids, reference). The target specification is only used server-side; the agent has it already.
- The user's reference text is never echoed back to the LLM (results only say `reference: "user"`).
- `tests/m4_reference_guard_test.py::test_nothing_from_excluded_items_reaches_the_llm` runs a fake agentic
  generation on a dataset item that probes every tool (including a variant of the target as the diagram
  query, and LLM-supplied `reference_item_id` / `exclude_item_ids` overrides) and asserts that nothing
  distinctive of the excluded items (diagram lines and component / interface names of any variant that do
  not occur in the specification or in non-excluded items), no excluded id, no `expert_median` and no
  hidden-context key appear in anything the LLM received.
- Not covered by the MCP guarantees: `AGENTIC_TOOL_BACKEND=inprocess` (offline CLI only), whose tools compare
  against the target's own diagram by design.

### Demo flow: expert comparison goes to the human, not the agent

On the Generate page, a generation started from a demo dataset item shows **Evaluate against the expert
diagram**: it opens Evaluate (the existing hand-off) with the item's expert diagram pre-filled as the
reference. That comparison is the human evaluation; the agent never sees the expert diagram.
