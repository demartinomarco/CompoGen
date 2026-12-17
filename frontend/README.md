# CompoGen Frontend (`web`)

> SvelteKit web application to generate, evaluate and search UML component diagrams with the CompoGen
> backend.

## Overview

The `web` service is the UI and the BFF (backend for frontend) of CompoGen (PLAN §3.1). The browser
only talks to SvelteKit; SvelteKit server routes call the gateway (`api`) with the user's session, and
render diagrams through a PlantUML server.

Pages:

- **Generate**: specification (free text or a random dataset example) on the left; on the right, the
  thinking steps and tool calls followed by the diagram (Code / Image / Graph). It generates
  automatically after you stop typing (debounced; the request in flight is aborted) or with the Generate
  button. A dataset example sets `source_item_id`, and a badge shows that the source item is excluded from
  the examples (leak filter). Actions: _Open in Evaluate_, _Feedback_ and _Save_ (with an LLM-suggested
  name). Feedback (thumbs up/down, also on each Search hit) and Save need an authorized account.
- **Evaluate**: three columns (specification | diagram | report). Adding a reference splits the diagram
  column into _generated_ and _reference_; picking an SE II item with two expert architectures opens the
  split automatically (v0 as generated, v1 as reference). The report is grouped by mode and family and
  shows the raw value, threshold, decision and π per metric, plus the heuristics table. Feedback and Save.
- **Search**: specifications or diagrams, by text or by diagram (cross-modal), mode and dataset filters,
  pages of 10 results (title, score, snippet). A result opens a centered dialog with the specification and
  every base diagram alternative.
- **Data** (logged in): your saved generations, sortable by date or title: view, evaluate, rename, delete.
- **Manage** (admins): users (authorize/revoke, make/remove admin, change password, delete) and all feedback.

The configuration panel (top-right icon on Generate and Evaluate; a sheet on small screens) is driven by
`GET /v1/capabilities`. Options that the selected model or the other options don't allow are disabled,
with the rule description as a tooltip. Coercions such as agentic mode ⇒ few-shot,
RAG and CoT off, are applied and shown
(`src/lib/config/constraints.ts` mirrors `uml_generator/domains/constraints.py`; the backend stays
authoritative).

## Getting started

Requirements: Node.js 22 and npm.

```bash
cd frontend
npm ci               # exact versions from package-lock.json
npm run dev          # http://localhost:5173, mock gateway when API_URL is unset
```

### Environment

All values are read at runtime (`$env/dynamic/*`), so one build works in every environment.

| Variable                                                     | Meaning                                                                                                                                                    |
| ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `API_URL`                                                    | Gateway base URL, e.g. `http://api:8000`. `DIAGRAM_API_URL` is accepted as a legacy fallback.                                                              |
| `MOCK_API`                                                   | `1`: serve the built-in mock gateway; `0`: never. Unset: mock in `npm run dev` when no `API_URL` is set.                                                   |
| `PLANTUML_SERVER_URL`                                        | plantuml-server for the Image view, e.g. `http://plantuml:8080`. Unset: the Image view explains how to enable it and offers the Graph view.                |
| `PUBLIC_GITHUB_URL`, `PUBLIC_PROJECT_URL`, `PUBLIC_DOCS_URL` | Navbar icon links; empty means disabled — except GitHub, which defaults to the repository URL, and the project page, which defaults to the exemplars page. |
| `SESSION_COOKIE_SECURE`                                      | Force the `Secure` cookie flag on (`1`) or off (`0`). Default: on in production builds.                                                                    |
| `ORIGIN`, `PORT`                                             | adapter-node settings (`node build` listens on 3000 by default).                                                                                           |

`GET /health` returns 200 for container healthchecks.

### Mock mode

`MOCK_API=1` (or `npm run dev` without `API_URL`) serves an in-process gateway
(`src/lib/server/mock/`) that follows the gateway contract: real dataset items and expert diagrams from
`backend/resources/data`, the model catalog and metric registry from the backend, a fake SSE generation
stream with status, thinking, tool-call, output and record events, term-overlap search and evaluation, and
in-memory users. Mock accounts: `admin/admin` (admin), `user/user` (authorized), `pending/pending` (waiting
for authorization). Results are illustrative only; the navbar shows a "mock data" badge.

To switch to the real gateway, set `API_URL` (and `PLANTUML_SERVER_URL`). Nothing else changes: all calls go
through `gatewayFetch` (`src/lib/server/gateway.ts`).

### Scripts

| Command                               | What it does                                                                                                                     |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `npm run check`                       | svelte-check (types)                                                                                                             |
| `npm run lint`                        | prettier + eslint                                                                                                                |
| `npm test`                            | vitest: logic, stores, BFF and mock gateway in Node (`*.test.ts`); components in jsdom with Testing Library (`*.svelte.test.ts`) |
| `npm run build`                       | production build (adapter-node, `node build`)                                                                                    |
| `npm run gen:api-types [path-or-url]` | regenerate `src/lib/api/types.ts` from the gateway OpenAPI (default `../dev/contracts/api.openapi.json`)                         |
| `npm run gen:mock-fixtures`           | rebuild the mock fixtures from the backend (needs the repo `.venv`)                                                              |

## Structure

```
src/
├── hooks.server.ts                 # session cookie → GET /v1/auth/me (cached 30 s per session) → locals.session
├── lib/
│   ├── api/                        # generated OpenAPI types, schema aliases, browser client (→ /api/v1)
│   ├── config/constraints.ts       # capability rules: disabled controls, coercions, violations
│   ├── generation/stream.ts        # SSE parser + reducer for the generation stream
│   ├── plantuml/                   # PlantUML subset parser, elkjs layered layout
│   ├── server/                     # gateway client, session adapter + cache, config, mock gateway, PlantUML encoding
│   ├── stores/                     # page handoff (Generate → Evaluate), auth dialog state
│   └── components/
│       ├── app/                    # navbar, auth and password dialogs, theme toggle
│       ├── config/                 # config side panel, generation / evaluation forms
│       ├── diagram/                # DiagramViewer (Code / Image / Graph), xyflow nodes
│       ├── evaluation/             # MetricReport
│       ├── feedback/               # FeedbackButton
│       ├── generation/             # AgenticOutputView, AgenticStepCard, SaveDialog
│       ├── items/                  # ItemViewerDialog, DemoPicker, SourceItemBadge
│       └── ui/                     # shadcn-svelte primitives
└── routes/
    ├── generate/ evaluate/ search/ data/ manage/
    ├── api/v1/[...path]/           # BFF proxy to the gateway (streams SSE, forwards X-Forwarded-For)
    ├── api/v1/auth/{login,logout}/ # set / clear the httpOnly session cookie
    ├── api/render/                 # PlantUML → SVG through PLANTUML_SERVER_URL
    └── health/
```

## Sessions

The BFF keeps the gateway session token in the httpOnly `compogen_session` cookie and never returns it to
the browser. `hooks.server.ts` resolves the session with `GET /v1/auth/me` and caches the answer for 30 s per
session (`src/lib/server/sessionCache.ts`); the cache entry is dropped on logout, on any `POST`/`PATCH` to
`/v1/auth/*` (e.g. a password change) and on a 401. Only the UI's view is cached: every proxied call still
carries the token and the gateway enforces authorization, so a change made by an admin (authorize, revoke,
make admin) shows up in the affected user's UI within 30 s.

## CI and end-to-end test

CI ([`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs `npm ci`, `npm run check`,
`npm run lint`, `npm test` and `npm run build` on Node 22. The compose-level smoke test (`make e2e`,
[`../Docker/e2e.sh`](../Docker/e2e.sh)) drives the real stack through this BFF like a browser does.

Contract gaps and assumptions: [`docs/api-gaps.md`](docs/api-gaps.md).
