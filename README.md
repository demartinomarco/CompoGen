# CompoGen: Automatic Generation and Evaluation of Component Diagrams

<img src="logo.png" alt="CompoGen logo" width="256">

> Monorepo for the **CompoGen** practical course projec: An AI-powered workbench for generating, verifying, and evaluating PlantUML component diagrams from natural language software specifications.

---

## Overview

**CompoGen** is a full-stack platform designed to explore and evaluate Large Language Models (LLMs) in software architecture modeling. It allows users to generate standardized PlantUML component diagrams from informal requirements using customizable prompting strategies (few-shot, chain-of-thought through native model thinking, retrieval-augmented examples), grammar constraints, and agentic self-correction loops whose tools are served over MCP.

It is also the **replication package** of the ICSA 2027 submission (branch `dev-icsa`): the experiment, evaluation and calibration pipeline, the shipped results (`backend/results.tar.gz`) and the analysis notebooks are kept intact, and the interactive services are built on top of the same core package.

The project is split into these components:

- **[Backend (`backend/`)](./backend/):** The Python core package `uml_generator` (prompting, model clients, metrics, calibration, datasets) and thin FastAPI / MCP services on top of it: the API gateway, generation, evaluation, search and the MCP tool server. It also holds the ICSA command-line pipeline (`python -m uml_generator.tools.*`). LLMs are reached remotely only: llama.cpp models through a llama-server / llama-swap endpoint, and Gemini, OpenAI and Mistral through their APIs.
- **[Frontend (`frontend/`)](./frontend/):** A SvelteKit web application (UI + backend-for-frontend) for generation, evaluation, search, saved data and user management, with real-time diagram rendering.
- **[Containers (`Docker/`, `compose.yaml`)](./Docker/README.md):** One image per service and the compose stack (Postgres, Elasticsearch, Redis, a sandboxed PlantUML server, and an optional bundled LLM server).

---

## System Architecture

The system has two planes. The **interactive service plane** answers users; the **data and experiment plane**
produces the datasets, the search index, the calibrations and the paper results. They share the core package
but meet at run time **only through offline artifacts**: the search index, the shipped calibrations and the
read-only dataset.

```
 INTERACTIVE SERVICE PLANE                                                     (compose.yaml, Docker/)
 ───────────────────────────────────────────────────────────────────────────────────────────────────
   Browser ──► web (SvelteKit UI + BFF, session cookie) ──► plantuml (sandboxed SVG/PNG rendering)
                 │  /api/v1/*
                 ▼
               api (gateway: auth, users, rate limits, saved data, feedback) ──► Postgres, Redis
                 │
       ┌─────────┼──────────────────┬───────────────────────┐
       ▼         ▼                  ▼                       ▼
   generation  evaluation         search                   mcp (agent tools: search, syntax,
   (prompting,  (8 metrics,       (BM25 / kNN /             evaluate_diagram; hidden context,
    direct /    heuristics,        structural re-rank)      leak guard)
    agentic) ─┐ calibrated π)        │  ▲                     │      ▲
       │      └──── agentic tools over MCP ─────────────────────────┘
       │            │                │  └── Elasticsearch     └──► search, evaluation
       ▼            ▼                ▼
   remote LLM endpoint (llama-server / llama-swap, or the `local-llm` profile) and provider APIs
   (Gemini, OpenAI, Mistral): chat, grammar-constrained decoding, LLM judges, embeddings

                     ▲ read-only dataset   ▲ shipped calibrations   ▲ search index (built from the dataset)
 ════════════════════╪═════════════════════╪════════════════════════╪═══════════ offline artifacts only
                     │                     │                        │
 DATA & EXPERIMENT PLANE                                               (backend/, python -m uml_generator.tools.*)
 ───────────────────────────────────────────────────────────────────────────────────────────────────
   datasets (resources/data: SE II exams, LiSSA; expert diagrams + variants)
       │
       ├──► index build (build_search_index, or at search startup)
       ▼
   ICSA runners: experiments (generation grids) ──► evaluation (syntax, CodeBLEU, embeddings, graph,
   LLM judges, heuristics) ──► calibration (thresholds, π) ──► extract_eval ──► results/ (results.tar.gz)
                                                                                  │
                                                                                  ▼
                                              notebooks/icsa2027_*.py ──► results/icsa2027 (paper tables, figures)
```

### Generation flow (inside the generation service)

```
                                 ┌─────────────────────────────────────────┐
                                 │            SvelteKit Web UI             │
                                 │              (frontend/)                │
                                 └────────────────────┬────────────────────┘
                                                      │ HTTP / SSE Stream (through the BFF and the gateway)
                                                      ▼
                                 ┌─────────────────────────────────────────┐
                                 │           Generation service            │
                                 │  prompt: few-shot × CoT × RAG, leak     │
                                 │  filter on the source item              │
                                 └────────────────────┬────────────────────┘
                                                      │
                       ┌──────────────────────────────┴──────────────────────────────┐
                       ▼                                                             ▼
         ┌───────────────────────────┐                                 ┌───────────────────────────┐
         │  Direct Inference Engine  │                                 │   Agentic Loop Workflow   │
         └─────────────┬─────────────┘                                 └─────────────┬─────────────┘
                       │                                                             │
                       │ ┌───────────────────────────────────────────────────────────┘
                       │ │ (Iterative loop: Think ➔ Candidate ➔ Tool Check ➔ Refine)
                       ▼ ▼
        ┌───────────────────────────────┐                             ┌───────────────────────────────┐
        │       Model Execution         │                             │   Verification Tools (MCP)    │
        ├───────────────────────────────┤                             ├───────────────────────────────┤
        │ • llama.cpp endpoint (GCD)    │ ◄─────────────────────────► │ • PlantUML Syntax Checker     │
        │ • Remote: Gemini, GPT, Mistral│                             │ • Dataset search              │
        └───────────────────────────────┘                             │ • Metrics vs a user reference │
                                                                      └───────────────────────────────┘
```

---

## Repository Structure

```
.
├── compose.yaml                   # The whole stack (see Docker/README.md); .env.example documents every variable
├── Makefile                       # make up / e2e / icsa-check / ... (wraps docker compose and the checks)
├── Docker/                        # One folder per image, compose overrides (local-llm, GPU), e2e.sh
├── .github/workflows/ci.yml       # CI: backend (ruff, pytest), frontend (check, lint, test, build), compose
├── backend/                       # Python core package, services and the ICSA replication package
│   ├── src/uml_generator/         # Core package (domains, prompts, inference, evaluation, search, gateway, services)
│   ├── resources/                 # Datasets (SE II Exams, LiSSA), Jinja2 prompt templates, GBNF grammar
│   ├── tests/                     # pytest (live tests opt-in with COMPOGEN_LIVE_TESTS=1)
│   ├── notebooks/                 # Paper analysis (icsa2027_*.py / .ipynb)
│   ├── docs/                      # Service documentation (m1–m5, MCP)
│   ├── results.tar.gz             # Shipped ICSA results
│   ├── pyproject.toml             # Package metadata; dependency groups in requirements/*.txt
│   └── README.md                  # Detailed backend documentation
│
└── frontend/                      # SvelteKit interactive web dashboard (UI + BFF)
    ├── src/
    │   ├── lib/                   # UI components, domain feature modules, and stores
    │   └── routes/                # Pages and server API proxy routes
    ├── package.json               # Node.js dependencies
    └── README.md                  # Detailed frontend documentation
```

---

## Key Features

1. **Dual Generation Pipelines:**
   - **Direct Inference:** Quick, one-shot diagram generation using grammar prompting or token-level Grammar-Constrained Decoding (GCD), with few-shot, chain-of-thought (native thinking) and retrieval-augmented (lexical or semantic) examples.
   - **Agentic Loop Mode:** Autonomous reasoning workflow where the LLM produces a candidate diagram, calls tools served by the MCP server (syntax check, dataset search, metrics against a reference the user provides), and iteratively refines the diagram until output quality meets criteria or reaches the iteration limit.
   - **No data leaks:** when the specification comes from a dataset item, that item and its near-duplicates are excluded from every example, search result and tool.

2. **Interactive Workbench:**
   - Adjust dataset items, few-shot example counts, system prompts, and decoding rules on the fly; options a model doesn't support are disabled with the reason.
   - Real-time SSE streaming for step-by-step visibility into agentic reasoning and tool outputs.
   - Code, rendered image and graph views of every diagram; search over specifications and diagrams; saved generations, evaluations and feedback for authorized users; an admin page.

3. **Multi-Dimensional Automated Metrics:**
   - **Syntactic:** PlantUML grammar parser rate, CodeBLEU.
   - **Semantic:** Vector embedding similarity, LLM-as-a-judge classification.
   - **Structural:** Graph overlap and alignment matching, plus structural heuristics.
   - Calibrated decisions and π (with model, backend and dataset provenance; stale calibrations are reported as uncalibrated).

---

## Quick Start

### With Docker Compose (recommended)

Requirements: Docker Engine with Compose v2.24+, about 4 GB of RAM (without the LLM).

```bash
cp .env.example .env          # fill in ADMIN_PASSWORD, SESSION_SECRET, POSTGRES_PASSWORD, the LLM endpoint, API keys
```

- **External LLM endpoint (default):** set `LLAMA_CPP_BASE_URL` and `LLAMA_CPP_API_KEY` to an existing
  llama-server / llama-swap, then `make up` (= `docker compose up -d --build`).
- **Bundled LLM server (`local-llm` profile):** put the GGUF files in `./models`, then `make up-local-llm`
  (CPU) or `make up-gpu` (CUDA).

Open <http://localhost:3000> and log in with the admin account from `.env`. `make health` checks every
service, `make e2e` runs the end-to-end smoke test, `make down` stops the stack. Details, variables and
troubleshooting: [`Docker/README.md`](./Docker/README.md).

### Development setup

```bash
python3.12 -m venv .venv                       # Python 3.12 (the pinned dependencies need it)
.venv/bin/pip install -e "backend[dev]"        # full ICSA set + pytest, httpx, ruff
cd backend && ../.venv/bin/python -m pytest tests/ -q && ../.venv/bin/ruff check .

cd ../frontend && npm ci                       # Node.js 22
npm run dev                                    # http://localhost:5173 (mock gateway when API_URL is unset)
npm run check && npm run lint && npm test && npm run build
```

Running the Python services outside Docker (`uvicorn uml_generator.services.<service>.app:app`) and the
legacy single-process API (`uml-api`) are described in [`backend/README.md`](./backend/README.md).

### Replicating the ICSA results

```bash
.venv/bin/pip install -r backend/requirements/analysis.txt
make icsa-check        # prompt regression goldens + paper analysis reproduced from results.tar.gz
```

The full replication (experiments, evaluation, calibration, `run_smoke_test`) is described in
[`backend/README.md`](./backend/README.md).

---

## Subproject Documentation

For detailed information on configuring specific models, running CLI benchmark suites, or customizing UI components, refer to the individual README files:

- [**Backend Documentation (`backend/README.md`)**](./backend/README.md) — services, setup, CLI evaluation tools, calibration scripts, model configurations and the ICSA replication.
  - [Prompting (M1)](./backend/docs/m1_prompting.md) · [Search (M2)](./backend/docs/m2_search.md) · [Evaluation (M3)](./backend/docs/m3_evaluation.md) · [MCP and agentic generation (M4)](./backend/docs/m4_mcp.md) · [API gateway (M5)](./backend/docs/m5_gateway.md)
- [**Frontend Documentation (`frontend/README.md`)**](./frontend/README.md) — SvelteKit architecture, component layout, and UI customization ([contract notes](./frontend/docs/api-gaps.md)).
- [**Docker Documentation (`Docker/README.md`)**](./Docker/README.md) — images, compose profiles, environment, end-to-end test, CI, troubleshooting.
