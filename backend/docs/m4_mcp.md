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
  - `GenerationService.create_default()` defaults to `mcp` (`MCP_SERVICE_URL`).
  - A bare executor (CLI) defaults to `inprocess`, which keeps the old `DiagramToolProvider` and needs the
    evaluation group.
- The provider tool loops (`inference/clients/*`, `agentic_tools.py`) are unchanged. As a result, the
  best-effort fallback "last diagram that passed `syntax_check`" only applies to the in-process tools.
  With MCP, the final answer or the last diagram candidate is used.
- SSE: event types are unchanged. `tool_result.response` is the structured tool result (`kind`, `hits` /
  `results` / `metrics`), which the UI can render.

## Prompt

Only the text inside `{% if agentic %}` in `base.jinja` changed (guideline 12, "Tool Usage"). It describes
the search and evaluation tools. Agentic-off prompts are byte-identical to the ICSA goldens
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
- `tests/remote_only_test.py`: the MCP modules are importable without the replication extra, and the
  generation and mcp apps import none of the evaluation-group modules (torch, codebleu, tree-sitter,
  isographs, scipy, sklearn, networkx).
- `tests/m4_live_test.py` (`COMPOGEN_LIVE_TESTS=1`): `evaluate_diagram` with the remote embedder. It skips
  off the KIT network.
