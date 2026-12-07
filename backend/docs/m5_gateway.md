# M5 — API gateway (`api` service)

The gateway (`uml_generator.services.api.app:app`) handles auth, users, persistence (generations,
evaluations, feedback), rate limits and constraint validation. It forwards compute calls to the
generation, evaluation and search services. The core code is in `uml_generator/gateway/`:

| Module | Content |
|---|---|
| `config.py` | `GatewaySettings.from_env()`: every environment variable (table below) |
| `models.py` | SQLAlchemy 2 models; JSON columns are JSONB on PostgreSQL |
| `migrations/` | Alembic environment and revisions (no `alembic.ini` needed) |
| `database.py` | engine factory (SQLite: foreign keys on), `upgrade()` / `downgrade()` |
| `security.py` | argon2id password hashes, opaque session tokens (stored as HMAC/SHA-256) |
| `users.py` | accounts, sessions, default admin, admin safety rules |
| `data.py` | owner-scoped generations / evaluations / feedback, dataset listing |
| `ratelimit.py` | `limits`-based limiter (Redis or in-memory) |
| `clients.py` | httpx clients for the compute services, JSON and SSE pass-through |
| `seed.py` | dataset seeding from `resources/data` |
| `runtime.py` | `Gateway`: lazily creates the DB (migrations + default admin), limiter and clients |

The routes are in `services/api/routes.py`, and the dependencies (principal, permissions, rate limits) are in
`services/api/deps.py`.

## Running

```bash
cd backend
python -m uml_generator.tools.gateway_migrate          # alembic upgrade head + default admin
python -m uml_generator.tools.gateway_seed             # datasets / items / diagrams (idempotent)
python -m uml_generator.tools.gateway_create_admin --username alice   # prompts for the password
uvicorn uml_generator.services.api.app:app --proxy-headers --forwarded-allow-ips="$FORWARDED_ALLOW_IPS"
```

With `GATEWAY_AUTO_MIGRATE=1` (the default), the first request that touches the database also runs
the migrations and creates the default admin, so the migrate step is optional in development.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./compogen-gateway.sqlite3` | SQLAlchemy URL. `postgres://` / `postgresql://` are mapped to `postgresql+psycopg://` |
| `GATEWAY_AUTO_MIGRATE` | `1` | Run `alembic upgrade head` on first DB use |
| `REDIS_URL` | unset | Rate-limit storage (e.g. `redis://redis:6379/0`). Without it, limits are in-memory per process |
| `RATE_LIMIT_ENABLED` | `1` | `0` disables rate limiting |
| `RATE_LIMIT_ANONYMOUS` | `20/minute;200/day` | Per-IP limit for anonymous and unauthorized users |
| `RATE_LIMIT_USER` | `60/minute;2000/day` | Per-user limit for authorized users |
| `RATE_LIMIT_AUTH` | `10/minute` | Per-IP limit on login and registration |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | unset | Default admin, created when no admin exists. An existing user with that name is promoted and its password is reset to `ADMIN_PASSWORD` (so a pre-registered name can't be taken over). The password needs at least 8 characters and must not be a placeholder such as `change-me`, otherwise no admin is created (logged as an error). Without both variables and without an admin, a warning is logged |
| `ALLOW_REGISTRATION` | `1` | Self-registration on/off |
| `SESSION_SECRET` | unset | HMAC key for the stored token hashes. Changing it logs everyone out. When unset (or a placeholder such as `change-me`, which is logged too), tokens are stored as plain SHA-256 (still not reversible: tokens are 256-bit random) and a warning is logged; set it in production |
| `SESSION_TTL_HOURS` | `168` | Session lifetime, extended on use |
| `SESSION_COOKIE_NAME` | `compogen_session` | Cookie the API also reads the token from |
| `GENERATION_SERVICE_URL` | `http://localhost:8001` | |
| `EVALUATION_SERVICE_URL` | `http://localhost:8002` | |
| `SEARCH_SERVICE_URL` | `http://localhost:8003` | |
| `GENERATION_TIMEOUT_SECONDS` | `600` | Read timeout for generation and SSE streams |
| `SERVICE_TIMEOUT_SECONDS` | `120` | Read timeout for evaluation and search |
| `MAX_REQUEST_BYTES` | `8388608` | Largest accepted request body (8 MiB). Larger bodies (by `Content-Length` or while streaming) get 413 |
| `DATASET_ROOT` | `resources/data` | Default root for `gateway_seed` |
| `FORWARDED_ALLOW_IPS` | (uvicorn) `127.0.0.1` | Proxies whose `X-Forwarded-For` uvicorn trusts. Set it to the `web` container (or `*` only when `api` isn't reachable by clients) |

Limits use the `limits` syntax: `N/second|minute|hour|day`, with several limits separated by `;`.
Each route group (`generate`, `evaluate`, `search`, `suggest-name`) has its own counters.

## Auth and sessions (what the BFF does)

- `POST /v1/auth/login` with `{username, password}` returns a `LoginResponse`:
  `{user, can_save, expires_at, token}`. The token is an opaque 256-bit string. The database stores
  only its hash.
- **The SvelteKit BFF** keeps the token in an `httpOnly; Secure; SameSite=Lax` cookie that it sets
  itself (on its own domain, with `expires_at` as the expiry). On every server-side call to the API it
  sends `Authorization: Bearer <token>`. Browser JavaScript never sees the token. The API also accepts
  the token from the `SESSION_COOKIE_NAME` cookie for direct use (Swagger, curl), but Bearer takes
  precedence.
- The BFF must forward the end user's address in `X-Forwarded-For` so that anonymous per-IP limits
  apply per user and not to the BFF itself (uvicorn `--proxy-headers` + `FORWARDED_ALLOW_IPS`).
- **CORS / CSRF.** The API sets no CORS headers, so browsers can't call it cross-origin with
  credentials; it is meant to be reachable only by the BFF (internal network). The BFF authenticates
  with the Bearer header, which browsers never add on their own, so the API itself is not exposed to CSRF.
  The `compogen_session` cookie fallback is for direct use (Swagger, curl) only: don't publish the API on
  a browser-reachable origin that shares cookies with the web app. CSRF protection for the browser-facing
  cookie is the BFF's job (`SameSite=Lax` plus SvelteKit's origin check on form posts).
- `X-Forwarded-For` is trusted only from `FORWARDED_ALLOW_IPS`. Never set it to `*` when the API port is
  reachable by clients directly: they could then pick any address and dodge the per-IP limits.
- `GET /v1/auth/me` returns `SessionInfo`. An invalid or expired token is treated as anonymous
  (`user: null`), so the BFF should then clear its cookie. `POST /v1/auth/logout` deletes the session.
- Sessions slide: each use extends `expires_at` by `SESSION_TTL_HOURS`, at most once a minute.
- Password changes (own or admin reset) end the user's other sessions.
- Registration creates `is_authorized=false` users. They can log in (the UI can show "awaiting
  authorization" because `can_save=false`), but for permissions and rate limits they count as anonymous,
  as in JupyterHub NativeAuthenticator. Usernames are case-insensitive: they are stored in lower case
  and match `[a-z0-9][a-z0-9_.-]{2,63}`.

## Authorization matrix

| Principal | generate / evaluate / search / items / capabilities | save + read own data, feedback | admin | rate limit |
|---|---|---|---|---|
| anonymous | yes | 401 | 401 | per IP, `RATE_LIMIT_ANONYMOUS` |
| pending / revoked | yes | 403 | 403 | per IP, `RATE_LIMIT_ANONYMOUS` |
| authorized user | yes | yes (own rows only, others' rows are 404) | 403 | per user, `RATE_LIMIT_USER` |
| admin (`is_admin` and `is_authorized`) | yes | yes (own rows) | yes | exempt |

Admin safety rules (409): an admin cannot unmake, revoke or delete themselves, and the last effective
admin can never be removed. Making a user admin also authorizes them. A request that makes a user admin
while revoking their authorization returns 422.

## Endpoints

| Method and path | Auth | Notes |
|---|---|---|
| `GET /health` | – | |
| `GET /v1/capabilities` | – | local (catalog + constraint rules) |
| `GET /v1/models[?role=generation\|embedding]` | – | local catalog |
| `GET /v1/datasets` | – | seeded datasets/items with base diagram ids (demo picker) |
| `POST /v1/generate` | – (rate limited) | validated with `domains/constraints` first (422), then forwarded. `Accept: text/event-stream` relays the SSE stream |
| `POST /v1/generations/suggest-name`, `POST /v1/suggest-name` | – (rate limited) | → generation `/v1/suggest-name` |
| `GET /v1/metrics` | – | → evaluation |
| `POST /v1/evaluate`, `POST /v1/evaluate/{metric}` | – (rate limited) | → evaluation |
| `POST /v1/search/{specifications,diagrams}/from-{text,diagram}`, `POST /v1/search` | – (rate limited) | mode checked per combination (422), → search |
| `GET /v1/items/{item_id}` | – | → search |
| `GET /v1/generations?sort=date\|title&order=asc\|desc&page&page_size` | saver | `GenerationSummary[]`, `X-Total-Count` header |
| `POST /v1/generations` `{name, record}` | saver | 201 `GenerationSummary`. Stores every record field plus a capability snapshot of the model. `name` is trimmed and must then be 1–200 characters (else 422) |
| `GET /v1/generations/{id}` | saver | `GenerationRecord` (`id` = saved id) |
| `PATCH /v1/generations/{id}` `{name}` | saver | rename (same name rule as on save) |
| `DELETE /v1/generations/{id}` | saver | linked evaluations/feedback are kept and unlinked |
| `GET /v1/evaluations?generation_id&order&page&page_size` | saver | `EvaluationSummary[]`, `X-Total-Count` |
| `POST /v1/evaluations` `{report, generation_id?}` | saver | 201 `SavedEvaluation`. The generation must be the user's own (else 404) |
| `GET /v1/evaluations/{id}`, `DELETE /v1/evaluations/{id}` | saver | |
| `POST /v1/feedback` `{target_type, target_id, rating, comment?, snapshot?}` | saver | linked to the user's saved target (snapshot taken server-side), or stored with the client `snapshot` for unsaved results (404 if neither); `target_type: "search"` (thumbs on one search hit, `target_id` = the hit id) is never linked and requires a `snapshot`; the UI sends only up/down (`comment` is legacy) |
| `GET /v1/feedback` | saver | own feedback |
| `POST /v1/auth/register` | – (auth limit) | 201 pending user; 409 taken; 403 when registration is disabled |
| `POST /v1/auth/login` | – (auth limit) | `LoginResponse` with token; 401 on bad credentials |
| `POST /v1/auth/logout` | – | 204 |
| `GET /v1/auth/me` | – | `SessionInfo` |
| `POST /v1/auth/password` `{current_password, new_password}` | logged in | 403 on a wrong current password |
| `GET /v1/admin/users` | admin | pending users first |
| `PATCH /v1/admin/users/{id}` `{is_authorized?, is_admin?}` | admin | safety rules above |
| `POST /v1/admin/users/{id}/password` `{new_password}` | admin | ends the user's sessions |
| `DELETE /v1/admin/users/{id}` | admin | cascades the user's sessions, generations, evaluations and feedback |
| `GET /v1/admin/feedback` | admin | all feedback (research export) |

Downstream errors pass through with their status and JSON body (e.g. the generation service's 422
`ConstraintViolationResponse`). An unreachable service returns 503 and a timeout returns 504. If an
SSE stream breaks mid-way, the gateway drops any partial frame and ends the stream with an `event: error`
frame in the generation service's `ErrorEvent` envelope (`{"type": "error", "data": {"error_type":
"UpstreamError", ...}}`).

## Schema

`users`, `sessions` (token hash, expiry), `datasets`, `dataset_items` (spec plus metadata from
`overview.csv`), `diagrams` (every tag: `base`, `rename`, `shuffle`, `shuffle_rename`, `details`, with the
architectural style), `generations` (every `GenerationRecord` field: resolved config, adjustments,
rendered prompt, examples with ids and scores, excluded ids, trace, diagram, raw output, output rule, generation_info,
timings, token usage, code version, template hashes, index version, plus name, source item, model id, a
capability snapshot of the model and the original record id), `evaluations` (candidate, spec,
reference item/diagram id or text, request config, results, calibration and code version, optional
generation link), `feedback` (target type/id, optional generation/evaluation link, rating, comment,
config snapshot). User-owned rows cascade on user deletion. There is no `models` table: the catalog is
dynamic (§3.6), so generations store the model id plus a capability snapshot.

## Tests

`tests/m5_*_test.py` run on SQLite with an in-memory limiter and `httpx.MockTransport` downstream services.
`tests/m5_integration_test.py` is opt-in and needs a throwaway database:

```bash
COMPOGEN_DB_TESTS=1 DATABASE_URL=postgresql://u:p@host:5432/db REDIS_URL=redis://host:6379/0 \
  pytest tests/m5_integration_test.py
```
