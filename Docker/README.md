# CompoGen with Docker

The whole stack is described by [`compose.yaml`](../compose.yaml) at the repository root. This directory
holds one folder per component with its `Dockerfile` (and config files), plus compose override files.

| Service                     | Image                                    | Role                                                                  | Reachable at                                        |
| --------------------------- | ---------------------------------------- | --------------------------------------------------------------------- | --------------------------------------------------- |
| `web`                       | `Docker/web` (SvelteKit, adapter-node)   | UI + BFF                                                              | **published**: `http://localhost:${WEB_PORT:-3000}` |
| `api`                       | `Docker/api`                             | gateway: auth, persistence, rate limits, routing                      | `http://api:8000`                                   |
| `generation`                | `Docker/generation`                      | prompting, direct / agentic generation                                | `http://generation:8000`                            |
| `evaluation`                | `Docker/evaluation`                      | metrics, heuristics, calibration registry                             | `http://evaluation:8000`                            |
| `search`                    | `Docker/search`                          | Elasticsearch-backed search                                           | `http://search:8000`                                |
| `mcp`                       | `Docker/mcp`                             | MCP tools for agents                                                  | `http://mcp:8000`                                   |
| `plantuml`                  | `plantuml/plantuml-server:jetty`         | PNG/SVG rendering                                                     | `http://plantuml:8080`                              |
| `postgres`                  | `postgres:16-alpine`                     | relational data                                                       | `postgres:5432`                                     |
| `elasticsearch`             | `elasticsearch:8.19.x` (single node)     | BM25 + kNN indices                                                    | `http://elasticsearch:9200`                         |
| `redis`                     | `redis:7-alpine`                         | rate-limit counters, caches                                           | `redis:6379`                                        |
| `llm` (profile `local-llm`) | `Docker/llm` (llama-swap + llama-server) | optional bundled LLM endpoint                                         | `http://llm:8080/v1`                                |
| `init-db`, `init-search`    | api / search images                      | one-shot init jobs (`init-search`: optional profile `prebuild-index`) | —                                                   |

Every Python service has `GET /health`, which the image healthcheck calls. Only `web` is published
(on `127.0.0.1` by default); everything else is reachable only on the compose networks:

- `edge`: `web`, `api`;
- `render`: `web`, `plantuml` (`internal`; plantuml runs with `PLANTUML_SECURITY_PROFILE=SANDBOX`, so
  diagram sources can't read files, URLs or environment variables);
- `services`: the Python services and `llm` (outbound traffic allowed, for the LLM endpoint and the
  provider APIs);
- `data`: `postgres`, `elasticsearch`, `redis`, `api`, `search` and the init jobs (`internal`: no
  outbound traffic).

## Setup

Requirements: Docker Engine with Compose v2.24+ (BuildKit). About 4 GB of RAM for the stack without
the LLM, and a few GB of disk for the images (the evaluation image carries CPU-only PyTorch).

```bash
cp .env.example .env        # at the repository root; fill in the values (never commit it)
docker compose up -d --build
docker compose ps           # every long-running service should become "healthy"
```

Open `http://localhost:3000`. Stop with `docker compose down` (add `--volumes` to delete the database,
the search index and the embedding cache).

A [`Makefile`](../Makefile) wraps the common commands: `make up`, `make up-local-llm`, `make up-gpu`,
`make health`, `make logs`, `make e2e`, `make down`, `make clean`.

## Environment

Compose reads the root `.env` (variable interpolation); see [`.env.example`](../.env.example) for the
documented list. What matters for Docker:

| Variable                                                                                                                                                | Purpose                                                                                                                                                                                                                                                                                     |
| ------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LLAMA_CPP_BASE_URL`, `LLAMA_CPP_API_KEY`                                                                                                               | llama.cpp endpoint (llama-swap / llama-server) and its bearer token                                                                                                                                                                                                                         |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`                                                                                                   | API models; providers without a key are hidden                                                                                                                                                                                                                                              |
| `DEFAULT_{GENERATION,JUDGE,EMBEDDING}_MODEL`, `COMPOGEN_MODEL*`                                                                                         | model catalog (PLAN §3.6)                                                                                                                                                                                                                                                                   |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`                                                                                                     | database; `DATABASE_URL` is derived from them in compose                                                                                                                                                                                                                                    |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `ALLOW_REGISTRATION`, `SESSION_*`, `RATE_LIMIT_*`, `GATEWAY_AUTO_MIGRATE`, `*_TIMEOUT_SECONDS`, `MAX_REQUEST_BYTES` | gateway (M5); set only on `api` and `init-db` (`x-gateway-env`). A placeholder `ADMIN_PASSWORD` (e.g. `change-me`) is refused (no admin is created) and a placeholder `SESSION_SECRET` is logged as a warning: set real values                                                              |
| `SEARCH_INDEX_PREFIX`, `SEARCH_EMBEDDING_MODEL`, `SEARCH_AUTO_INDEX`, `SEARCH_INDEX_RETRY_SECONDS`, `SEARCH_STRUCTURAL_*`                               | search (M2); set on `search` and `init-search` (`x-search-env`). Compose always uses the Elasticsearch backend                                                                                                                                                                              |
| `FORWARDED_ALLOW_IPS`                                                                                                                                   | proxies whose `X-Forwarded-For` the api trusts (uvicorn proxy headers are on; compose default `*`, the api isn't published)                                                                                                                                                                 |
| `RETRIEVAL_EMBEDDING_MODEL`, `GENERATION_SEARCH_SERVICE_URL`                                                                                            | generation (M1): retrieval embedding model; an empty `GENERATION_SEARCH_SERVICE_URL` switches generation to in-process retrieval                                                                                                                                                            |
| `AGENTIC_TOOL_BACKEND`                                                                                                                                  | generation (M4): agentic tools through the `mcp` service (`mcp`, the only accepted value). `inprocess` is **refused**: the service fails at startup, because the in-process tools compare against the target's own diagram (not leak-safe; offline CLI runs only)                           |
| `MCP_EVALUATION_TIMEOUT_SECONDS`, `MCP_ALLOWED_HOSTS`                                                                                                   | mcp (M4): time budget of one `evaluate_diagram` call (default 180 s); optional `host:port` allow-list that turns on DNS-rebinding protection (off by default: internal network only)                                                                                                        |
| `COMPOGEN_AUTO_CALIBRATION`, `COMPOGEN_AUTO_CALIBRATION_INTERVAL_SECONDS`, `COMPOGEN_AUTO_CALIBRATION_CONCURRENCY`, `COMPOGEN_MODEL_IDENTITY_UPSTREAM`  | evaluation (M3): automatic recalibration (default on, check every 600 s, 4 concurrent judge / graph calls); compose sets `COMPOGEN_CALIBRATION_DIR=/data/calibrations`. The served model identity (file, quantization) is read through llama-swap's `/upstream/<model>/` routes (`0` = off) |
| `COMPOGEN_CODE_VERSION`                                                                                                                                 | code version baked into the Python images (build arg; `make` passes the commit sha, default `unknown`)                                                                                                                                                                                      |
| `PUBLIC_GITHUB_URL`, `PUBLIC_PROJECT_URL`, `PUBLIC_DOCS_URL`                                                                                            | top-bar links (empty = disabled; GitHub and the project page default to the repository / exemplars URLs)                                                                                                                                                                                    |
| `WEB_BIND_ADDRESS`, `WEB_PORT`, `WEB_ORIGIN`                                                                                                            | where `web` is published and its public URL (adapter-node `ORIGIN`, default `http://localhost:$WEB_PORT`)                                                                                                                                                                                   |
| `SESSION_COOKIE_SECURE`                                                                                                                                 | Secure flag of the web session cookie (default on; `0` only for plain HTTP on a non-localhost host)                                                                                                                                                                                         |
| `ELASTICSEARCH_HEAP`                                                                                                                                    | Elasticsearch JVM heap (default `512m`)                                                                                                                                                                                                                                                     |
| `ELASTICSEARCH_DISK_THRESHOLD_ENABLED`                                                                                                                  | Elasticsearch disk watermarks (default `true`; `false` keeps a dev node writable on a nearly full disk)                                                                                                                                                                                     |
| `COMPOGEN_IMAGE_PREFIX`, `COMPOGEN_IMAGE_TAG`                                                                                                           | image names: `<prefix>/<service>:<tag>`                                                                                                                                                                                                                                                     |
| `COMPOGEN_BUILD_NETWORK`                                                                                                                                | `host` to build with the host network (see troubleshooting)                                                                                                                                                                                                                                 |

Service-to-service URLs are **fixed in compose** (`API_URL=http://api:8000`,
`GENERATION_SERVICE_URL=http://generation:8000`, `EVALUATION_SERVICE_URL`, `SEARCH_SERVICE_URL`,
`MCP_SERVICE_URL=http://mcp:8000/mcp`, `PLANTUML_SERVER_URL=http://plantuml:8080` (web only),
`ELASTICSEARCH_URL`, `REDIS_URL`, `DATABASE_URL`). The `localhost` values in `.env.example` are for
running the services outside Docker. A new variable a service needs must be added to the `x-backend-env`
block of `compose.yaml` (and documented in `.env.example`).

The web app reads its configuration at run time (`$env/dynamic/*`: `API_URL`, `PLANTUML_SERVER_URL`,
`MOCK_API` (always `0` in compose), `PUBLIC_*`, `SESSION_COOKIE_SECURE`, `ORIGIN`), so the image has no
build arguments; restart `web` after changing them. Its BFF proxies `/api/v1/*` to the gateway with the
session cookie and overwrites `X-Forwarded-For` with the client address (adapter-node
`getClientAddress()`, i.e. the socket peer). Behind a reverse proxy, set adapter-node's `ADDRESS_HEADER` /
`XFF_DEPTH` on `web`, otherwise every user shares the proxy's anonymous rate limit.

## LLM endpoint: external (default) or bundled

The backend never loads model weights (PLAN rule 10): every LLM call goes over HTTP.

**External endpoint (default).** Set `LLAMA_CPP_BASE_URL` (with or without `/v1`) and
`LLAMA_CPP_API_KEY` in `.env` to an existing llama-swap or llama-server. Nothing else to do. The endpoint
must be reachable from the containers: `localhost` there means the container itself, so for an endpoint
on the Docker host use `http://host.docker.internal:8080/v1` and add
`extra_hosts: ["host.docker.internal:host-gateway"]` to the Python services in an override file.

**Bundled `llm` container (profile `local-llm`).** llama-swap in front of llama.cpp's `llama-server`,
built from the upstream `ghcr.io/mostlygeek/llama-swap` images (which bundle a matching `llama-server`).
The template [`llm/config.yaml`](llm/config.yaml) serves:

| Model id           | GGUF file (env, default)                                     | Flags                                                                          |
| ------------------ | ------------------------------------------------------------ | ------------------------------------------------------------------------------ |
| `qwen3.5-9b`       | `LLM_CHAT_MODEL_FILE` (`Qwen3.5-9B-Q4_K_M.gguf`)             | `--jinja --reasoning-format deepseek`, `--ctx-size $LLM_CHAT_CTX_SIZE` (32768) |
| `embeddinggemma-2` | `LLM_EMBEDDING_MODEL_FILE` (`embeddinggemma-300M-Q8_0.gguf`) | `--embeddings`                                                                 |

Both stay loaded together (a llama-swap group with `swap: false`). Every `llama-server` runs with
`--api-key $LLAMA_CPP_API_KEY` and llama-swap checks the same key (`apiKeys`), so `LLAMA_CPP_API_KEY`
must be set; the container refuses to start without it.

1. Put the GGUF files in `./models` (or set `LLM_MODELS_DIR` to another host directory). The directory
   is mounted read-only at `/models`; no image downloads weights.
2. Start the stack with the override, which enables the `llm` service, sets
   `LLAMA_CPP_BASE_URL=http://llm:8080/v1` for every backend service and makes them wait for `llm`:

   ```bash
   docker compose -f compose.yaml -f Docker/compose.local-llm.yaml up -d --build   # or: make up-local-llm
   ```

   Alternative without the override file: in `.env` set `COMPOSE_PROFILES=local-llm` and
   `LLAMA_CPP_BASE_URL=http://llm:8080/v1` (the services then don't wait for the model server).

The model ids must match the catalog overlay (`backend/src/uml_generator/data/models.json`) and the
defaults `qwen3.5-9b` / `embeddinggemma-2` (PLAN §3.6). To serve other models, copy `llm/config.yaml`,
add entries, mount the copy (e.g. `./my-llm.yaml:/config/llm.yaml:ro` in an override) and set
`LLM_CONFIG=/config/llm.yaml`.

### GPU

The CUDA variant uses the upstream `cuda` llama-swap image and reserves NVIDIA GPUs. It needs the NVIDIA
driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/)
on the host.

```bash
docker compose -f compose.yaml -f Docker/compose.local-llm.yaml -f Docker/compose.gpu.yaml up -d --build
```

`LLM_GPU_LAYERS` (default `999` = all layers with the GPU override, `0` on CPU) and `LLM_GPU_COUNT`
(default `all`) tune the offload. Other upstream variants (`vulkan`, `intel`, …, or a pinned
`v<N>-<variant>` tag) can be selected with the `LLAMA_SWAP_TAG` build argument.

## Images

- `python-base` (`Docker/python-base`): Python 3.12 slim, user `compogen` (uid 10001), a virtualenv in
  `/opt/venv` with `requirements/core.txt` + `api.txt`, the `/health` healthcheck and the default command
  `uvicorn $SERVICE_APP` (configured with `UVICORN_*` variables, port 8000). It is a build-only compose
  service (profile `build-base`, never started) passed to the service builds as the named context
  `python-base`, so the shared layers exist once.
- `api`, `generation`, `evaluation`, `search`, `mcp`: `FROM python-base`; a `deps` stage builds wheels for
  the service's requirement groups (git is available there for `git+https` requirements such as
  `isographs`), the runtime installs them offline, then the `uml_generator` wheel with `--no-deps`
  (PLAN §5 packaging), then `resources/prompt` and `resources/data` into `/app` (the code uses paths
  relative to `backend/`). No image installs `llama-cpp-python`, `sentence-transformers` or
  `transformers` (the `replication` group).
  - Requirement groups per image: api: none beyond the base (set `API_REQUIREMENT_GROUPS`), generation:
    `generation` (`GENERATION_REQUIREMENT_GROUPS`), evaluation: `evaluation`, search: `search`, mcp: `mcp`.
    A Dockerfile's `REQUIREMENT_GROUPS` build argument takes any list of `backend/requirements/*.txt`
    names.
  - search: torch from the PyTorch CPU index too (structural re-rank with `isographs`).
  - evaluation: torch from the PyTorch CPU index (no CUDA wheels) and a build-time CodeBLEU check. The
    calibration sets ship as package data (`uml_generator/data/calibration_*.json`), so no results files
    are copied. `COMPOGEN_EVAL_METRIC_TIMEOUT_SECONDS` / `COMPOGEN_EVAL_GRAPH_WORKERS` tune the service. At startup and every 10 min it recalibrates the default embedding model and llama.cpp judge when the served model or the dataset changed (or no provenance is recorded yet) into the `calibrations` volume; progress in its `/health` (`details.auto_calibration`), `COMPOGEN_AUTO_CALIBRATION=0` turns it off (see `backend/docs/m3_evaluation.md`). The tree-sitter grammar ships as a wheel and the service code uses
    no NLTK data, so nothing is downloaded at build or run time.
  - generation: `generation.txt` includes the MCP client SDK; agentic tools go through the `mcp` service
    (`MCP_SERVICE_URL=http://mcp:8000/mcp`), so no evaluation dependencies. `AGENTIC_TOOL_BACKEND=inprocess`
    is refused by the service (startup error): the in-process tools are for offline CLI runs only.
  - mcp: the MCP SDK (`mcp.txt`); the MCP endpoint is `POST /mcp` (streamable HTTP), `/health` as usual.
    Its tools call `search` and `evaluation` (see `backend/docs/m4_mcp.md`).
- `web`: Node 24 slim, `npm ci` → `npm run build` → runtime with the production `node_modules` and
  `build/`, user `node`, `node build` on port 3000, healthcheck `GET /health`.
- `llm`: see above.

Building one image without compose:

```bash
docker build -f Docker/python-base/Dockerfile -t compogen/python-base backend
docker build -f Docker/search/Dockerfile --build-context python-base=docker-image://compogen/python-base \
  -t compogen/search backend
docker build -f Docker/web/Dockerfile -t compogen/web frontend
docker build -t compogen/llm:cpu Docker/llm          # --build-arg LLAMA_SWAP_TAG=cuda for GPUs
```

Volumes: `postgres-data`, `elasticsearch-data`, `embedding-cache` (one SQLite file per service:
`/data/embedding-cache/<service>.sqlite`, through `EMBEDDING_CACHE_PATH`), `calibrations` (the evaluation
service's automatic recalibrations and their resumable caches, `COMPOGEN_CALIBRATION_DIR`), and the `./models` bind mount
of `llm`.

## Init jobs

One-shot services that exit when done: `init-db` runs on every `docker compose up`; `init-search` only
when its profile is enabled (see below):

| Job           | Image  | Steps (`python -m …`, in order)                                                                                                                                                                                                                                                       | Provided by |
| ------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------- |
| `init-db`     | api    | `uml_generator.tools.gateway_migrate` (Alembic `upgrade head`, then the default admin from `ADMIN_USERNAME` / `ADMIN_PASSWORD` if no admin exists), `gateway_seed` (datasets, items, diagrams), `import_calibrations` (checks the packaged calibration sets; fails if there are none) | M5, M3      |
| `init-search` | search | `uml_generator.tools.build_search_index`                                                                                                                                                                                                                                              | M2          |

[`init/run-steps.sh`](init/run-steps.sh) (mounted into the containers) runs each module that exists in
the image and **skips modules that don't exist yet**, so the jobs succeed as no-ops until the steps above
are merged. A module that exists and fails makes the job fail. `api` starts only after `init-db`
completed successfully; nothing waits for `init-search` (indexing may take a while, and search can run
before the index exists). Every step must therefore be **idempotent**.

`init-search` is an optional prebuild in the compose profile `prebuild-index`, so `docker compose up`
does not start it (running it next to the search service's own startup build races). Run it explicitly
with `docker compose --profile prebuild-index up --no-deps init-search` (`make prebuild-index`), e.g. to
build the index before starting `search` with `SEARCH_AUTO_INDEX=0`. The `search` service itself checks the index at startup and, if it is
missing or stale (dataset version, embedding model, schema), builds it in a background thread. Meanwhile its
`/health` answers 200 with `status: indexing` (the container stays healthy; search routes answer 503 until
an index exists). When the embedding endpoint is unreachable (e.g. off the KIT network) it builds a
lexical-only index (`status: lexical-only`; semantic/structural search answer 503) and retries the full build
every `SEARCH_INDEX_RETRY_SECONDS` (default 600). `SEARCH_AUTO_INDEX=0` turns this off. See
`backend/docs/m2_search.md`.

- Extra arguments: `INIT_ARGS_<module with dots as underscores>`, e.g.
  `INIT_ARGS_uml_generator_tools_build_search_index=--recreate` (add it to the job's `environment`).
- Re-run the jobs: `docker compose up --no-deps init-db` (`make init`); the index prebuild with
  `make prebuild-index`.
- Logs: `docker compose logs init-db init-search`.
- To add a step, append the module to the job's `command` list in `compose.yaml`.

## End-to-end smoke test

[`e2e.sh`](e2e.sh) (`make e2e`) drives a running stack through the web app's BFF, like a browser (cookie
jar, httpOnly session cookie): web health → capabilities and datasets → register (pending) → admin login and
authorization → user login → item → lexical search (the source item must be excluded) → evaluation (syntax +
heuristics on the item's expert diagram) → save a generation and its evaluation → feedback → Data listings →
anonymous save refused → admin listings → logout; the test user (and its data) is deleted at the end. It
prints a pass/fail table (exit code 1 on a failure) and never prints passwords or tokens.

```bash
make up && make e2e                 # admin credentials: E2E_ADMIN_USERNAME / E2E_ADMIN_PASSWORD, else from .env
E2E_LLM=1 make e2e                  # + generation: zero-shot (SSE), few-shot, CoT, few-shot + CoT, RAG,
                                    #   RAG + CoT, GCD, agentic with MCP tools (needs the LLM endpoint)
```

Other knobs: `E2E_BASE_URL` (default `http://localhost:$WEB_PORT`), `E2E_MODEL` (`qwen3.5-9b`),
`E2E_INDEX_WAIT` (seconds to wait for the search index, 300), `E2E_KEEP=1` (keep the test user). The owner's
LLM endpoint is reachable from the KIT network only, so the generation steps run there (or with the
`local-llm` profile). Without `E2E_LLM` the save step uses a synthetic generation record. Each run makes three
auth calls; with the default `RATE_LIMIT_AUTH=10/minute`, wait a minute between repeated runs if a login step
reports HTTP 429.

## CI

[`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) (GitHub Actions) validates the compose files
(`docker compose config -q` without an env file, with `.env.example`, with every profile and with the
`local-llm` and GPU overrides) and checks `e2e.sh` with `bash -n`, next to the backend (ruff, pytest) and
frontend (check, lint, test, build) jobs. The image build (`docker buildx bake -f compose.yaml`, no push) runs
only on demand: Actions → CI → Run workflow with `build_images`. No secrets are needed.

## Troubleshooting

- **A service stays `starting` / `unhealthy`**: `docker compose logs <service>`; `docker inspect
--format '{{json .State.Health}}' <container>` shows the healthcheck output. `make health` calls every
  `/health` from inside the containers.
- **`pip` / `npm` can't resolve hosts during the build** (`Temporary failure in name resolution`): builds
  run on Docker's default bridge (`docker0`), while the stack runs on compose's own networks, so the
  build can fail on a host where the stack itself works. Two common causes:
  - the default bridge subnet (`172.17.0.0/16`) overlaps a host network (check `ip route` for a more
    specific `172.17.x` route on another interface): replies to containers then leave through that
    interface and the default bridge has no outbound traffic at all. Fix: move the bridge, e.g.
    `"bip": "10.200.0.1/24"` (and, if compose networks also collide, `"default-address-pools"`) in
    `/etc/docker/daemon.json`, then restart Docker;
  - DNS only (`systemd-resolved` on `127.0.0.53` and the public fallback DNS blocked): set
    `"dns": [...]` in `/etc/docker/daemon.json`.

  Workaround without changing the host: build on the host network with Buildx Bake, which reads
  `compose.yaml` directly and accepts the `network.host` entitlement that `docker compose build` can't
  pass: `COMPOGEN_BUILD_NETWORK=host docker buildx bake -f compose.yaml --allow network.host`
  (`make build-hostnet`), then `docker compose up -d` without `--build`.

- **Elasticsearch exits with `max virtual memory areas vm.max_map_count [65530] is too low`**: on the
  host, `sudo sysctl -w vm.max_map_count=262144` (persist it in `/etc/sysctl.d/`).
- **Elasticsearch is killed (exit 137)**: raise Docker's memory limit or lower `ELASTICSEARCH_HEAP`.
- **`llm` exits immediately**: `LLAMA_CPP_API_KEY` is empty, or the config doesn't validate
  (`docker compose logs llm`). A missing GGUF only logs a warning; requests for that model then fail.
- **Models listed as unavailable in the UI**: the endpoint isn't reachable from the containers
  (`localhost` in `LLAMA_CPP_BASE_URL` points at the container itself) or the key is wrong. Check from
  inside: `docker compose exec generation python -c "import os, urllib.request as u;
print(u.urlopen(u.Request(os.environ['LLAMA_CPP_BASE_URL'].rstrip('/').removesuffix('/v1') + '/v1/models',
headers={'Authorization': 'Bearer ' + os.environ['LLAMA_CPP_API_KEY']})).status)"`.
- **Port 3000 is taken**: set `WEB_PORT` (and `WEB_ORIGIN`) in `.env`.
- **Permission denied on a volume**: the Python services run as uid 10001; volumes created by an older
  image with another owner need `docker compose down --volumes` or a `chown`.
- **Code changes are not picked up**: `docker compose up -d --build <service>`; the dependency layers are
  cached, only the package layer is rebuilt.
