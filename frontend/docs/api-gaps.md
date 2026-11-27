# Frontend ↔ gateway: open gaps

What the web app (M6) needs that the gateway contract (`dev/contracts/api.openapi.json`, M5 gateway
`services/api`) does not provide yet, and what the frontend assumes meanwhile. Resolved items are kept
at the end for reference.

## Open

| #   | Owner   | Gap                                                                                                                                                                                                     | Frontend behaviour now                                                                                                                                                                                               |
| --- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| G4  | M4 / M5 | `GET /v1/capabilities` does not list the agent tools (MCP tool names) or which metrics the agent may use.                                                                                               | The config panel hard-codes `search_specifications`, `search_diagrams`, `evaluate_diagram`, `list_metrics` (`GenerationConfigForm.svelte`, `AGENT_TOOLS`). Add e.g. `capabilities.agent_tools: [{id, description}]`. |
| G5  | M3      | "Heuristics: all" has no catalogue in `GET /v1/metrics` (only `default_heuristics`).                                                                                                                    | The panel offers `default` / `all` only. A `heuristics_catalog` list would allow picking individual heuristics.                                                                                                      |
| G6  | M2 / M5 | The M2 search fields (`SearchHit.diagram_id`, `SearchHit.source`, `SearchPage.embedding_model`, `SearchPage.warnings`) are in `domains/contracts/search.py` but not in the exported `api.openapi.json`. | `src/lib/api/schema.ts` extends the generated types with these optional fields; remove the extension after re-exporting the contracts and running `npm run gen:api-types`.                                           |
| G7  | M1      | The graph view parses PlantUML client-side (`src/lib/plantuml/parse.ts`, component subset). PLAN M6d mentions a backend parser returning `{components, interfaces, provides, requires}`.                | Client-side parse. An endpoint (e.g. `POST /v1/diagrams/parse`) would keep the two parsers consistent; the frontend shape already matches.                                                                           |
| G8  | M1      | Thinking arrives as one event after the model call (no token streaming).                                                                                                                                | The reducer accepts an optional `delta: true` on `thinking`/`output` events to append to the previous step, so token streaming can be added without frontend changes.                                                |
| G9  | M5      | `GenerationRecord.id` from `/v1/generate` is the transient record id; feedback on an unsaved result sends it (or a client UUID) as `target_id` with the record as `snapshot`.                           | Works with M5 (`snapshot` is accepted for unsaved targets). If the gateway prefers a dedicated id, document it.                                                                                                      |
| G10 | M5      | No endpoint lists the evaluations of a saved generation together with the generation (Data page only shows generations).                                                                                | The Data page has View / Evaluate / Rename / Delete. `GET /v1/evaluations?generation_id=` exists and could be shown in the viewer later.                                                                             |

## Resolved (aligned with M5 / M1 / M2)

- **G1 dataset listing**: `GET /v1/datasets` → `[{name, items: [{id, name, base_diagram_ids}]}]` feeds the demo
  picker and the dataset filters.
- **G2 SSE schema**: M1 `GenerationEvent` (`event: <type>` + `data: {"type", "data"}`; `status`, `thinking`,
  `tool_call`, `tool_result`, `output`, terminal `record` or `error`). Parsed in `src/lib/generation/stream.ts`.
- **G3 session token**: `POST /v1/auth/login` returns `LoginResponse {user, can_save, expires_at, token}`. The BFF
  keeps the token in its own httpOnly cookie (`compogen_session`) and sends `Authorization: Bearer`. `GET
/v1/auth/me` with `user: null` clears the cookie. `extractToken` (`src/lib/server/session.ts`) also accepts
  `access_token`, an `Authorization` response header or a `Set-Cookie`.
- Saving: `POST /v1/generations {name, record}` (no `record_id`), `PATCH` rename, `X-Total-Count` paging;
  `POST /v1/evaluations {report, generation_id?}` → `SavedEvaluation`.
- Rate limits: 429 + `Retry-After` is shown as "Rate limit reached. Retry in N s.". The BFF forwards the end
  user's address in `X-Forwarded-For` on every call (`src/lib/server/gateway.ts`).
- Search snippets: HTML-escaped with `<mark>`; rendered through `safeSnippet` (`src/lib/snippet.ts`), which
  re-escapes everything and only lets `<mark>` (and legacy `<em>`) through.
