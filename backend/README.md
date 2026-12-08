# CompoGen: Automatic Generation and Evaluation of Component Diagrams

> Replication package for the paper *"CompoGen: Automatic Generation and Evaluation of Component Diagrams"*, submitted at the 20th International Symposium on Empirical Software Engineering and Measurement (ESEM 2026).

## Overview

**CompoGen** is an empirical framework for the automated generation and multi-dimensional evaluation of UML component diagrams from informal natural language specifications using Large Language Models (LLMs).

The study investigates how prompting strategies, grammar-based constraints, and model selection affect the quality of generated diagrams, and proposes an evaluation pipeline that combines syntactic, semantic, and structural metrics to enable reproducible, scalable assessment without relying on manual inspection.

Over **15,640 diagrams** were generated and evaluated across a diverse set of open-source and closed-source LLMs.

### Pipeline

```
Natural Language           Prompt             LLM
  Specification    ──►   Construction   ──►  Inference  ──►  PlantUML Diagram
                           │                                        │
                     Prompt Type                             Automated Evaluation
                     Few-Shot (0–3)                         ┌────────────────────┐
                     System Prompt                          │ Syntactic: parse   │
                     Grammar Prompting                      │   rate, CodeBLEU   │
                                                            │ Semantic: embedding│
                     Generation Settings                    │   similarity, LLM  │
                     Grammar-Constrained                    │   classification   │
                     Decoding (local only)                  │ Structural: graph  │
                                                            │   overlap          │
                     Model Selection                        └────────────────────┘
                     Self-Hosted / Remote API
```

### Interactive Service

Beyond the replication package, the backend serves two purposes:

1. **HTTP API Service:** Exposes a web endpoint framework (`uml-api`) that enables interactive frontend applications and external clients to generate, inspect, and evaluate PlantUML diagrams on demand.
2. **Experimentation & Evaluation Pipeline:** Provides a suite of tools for prompt engineering, local and remote LLM orchestration, agentic self-correction loops, and automated syntactic, semantic, and structural metric calculations.

In the service, generation can run either as standard direct generation or in **agentic loop mode**:

```
Natural Language
 Specification
       │
       ▼
Prompt Construction ──► Generation Strategy
                          │
                          ├─► Standard Direct Generation
                          │
                          └─► Agentic Loop Mode
                                ┌─────────────────────────────────────────────────┐
                                │ 1. Model Thinks & Reasons                       │
                                │ 2. Generates Candidate Diagram                  │
                                │ 3. Tool Calls (Syntax Check / Eval Tools)       │
                                │ 4. Evaluates Quality & Refines                  │
                                └─────────┬───────────────────────────────────────┘
                                          │ (Loops until target quality
                                          │  or tool call limit reached)
                                          ▼
                                    PlantUML Diagram
                                          │
                                          ▼
                                 Automated Evaluation
                                ┌────────────────────┐
                                │ Syntactic: parse   │
                                │   rate, CodeBLEU   │
                                │ Semantic: embedding│
                                │   similarity, LLM  │
                                │   classification   │
                                │ Structural: graph  │
                                │   overlap          │
                                └────────────────────┘
```

---

## Setup

**Requirements:** Python 3.12 (the pinned dependencies, e.g. `numpy~=2.2.6`, have no wheels for newer versions).

```bash
pip install -e .            # full ICSA replication set, as before
pip install -e ".[dev]"     # ... plus the test and lint tools (pytest, httpx, ruff)
pip install -r requirements/analysis.txt   # pandas, matplotlib: paper analysis (make icsa-check)
```

The project venv lives at the repository root (`../.venv`); run the commands below from `backend/`.

`pip install -e .` installs everything the ICSA replication CLI needs, including the in-process
`llama-cpp-python` (see its [installation guide](https://github.com/abetlen/llama-cpp-python) for GPU builds)
and `sentence-transformers`. The structural similarity metric uses
[`graphs_alignment`](https://github.com/vincenzo-scotti/graphs_alignment) (`isographs`), installed from Git.

### Dependency groups

The package metadata lives in `pyproject.toml`; the dependencies are listed once, per group, in
`requirements/<group>.txt`:

| Group | Content |
|---|---|
| `core` | domain logic, prompts, storage, remote LLM clients (OpenAI SDK for llama-server/llama-swap, OpenAI, Mistral, Gemini) |
| `generation` | generation service (empty for now: the clients are in `core`; in-process agentic tools also need `evaluation` until they move behind MCP) |
| `evaluation` | metrics: CodeBLEU/tree-sitter, `isographs` + CPU `torch`, `networkx` + `scipy` (heuristics), `joblib` |
| `search` | Elasticsearch client, `isographs` + CPU `torch` (structural re-rank), `joblib` |
| `mcp` | the MCP SDK (`mcp`), for the MCP server; the generation service uses it as a client |
| `api` | FastAPI and uvicorn |
| `replication` | ICSA in-process inference and notebooks only: `llama-cpp-python`, `sentence-transformers`, `transformers`, `accelerate`, `bitsandbytes`, `nltk`, `textstat` |
| `dev` | `pytest`, `httpx`, `ruff` |
| `analysis` | `pandas`, `matplotlib` (paper analysis notebooks; not part of the default install) |

The default install (`pip install -e .`) is `core` + `generation` + `evaluation` + `api` + `replication`, and
each group is also an extra (`pip install -e ".[dev]"`). Python packaging has no way to *remove* default
dependencies with an extra, so the service images, which must not pull the replication dependencies,
install the package without dependencies and then only the groups they need:

```bash
pip install --no-deps . && pip install -r requirements/core.txt -r requirements/api.txt -r requirements/evaluation.txt
```

`src/requirements.txt` still lists the full set (`pip install -r src/requirements.txt`).

### LLM endpoints and secrets

Secrets live in a `.env` file at the **repository root** (see `../.env.example` for every variable). The CLI
tools and the API load it explicitly (`uml_generator.env.load_project_env`; `COMPOGEN_ENV_FILE` points to
another file), and variables already set in the environment win.

The API and the new services access LLMs remotely only: llama.cpp models through the llama-server / llama-swap
endpoint in `LLAMA_CPP_BASE_URL` (bearer token `LLAMA_CPP_API_KEY`), with grammar-constrained decoding through
the request `grammar` field on both `/v1/chat/completions` and `/v1/completions`, and embeddings through
`/v1/embeddings` (`RemoteEmbeddingClient`).

The model catalog is dynamic (`uml_generator.domains.capabilities`): llama.cpp models are discovered from
the endpoint's `GET /v1/models` (cached, 300 s TTL), and `resources/models.json` (a symlink to the packaged
`src/uml_generator/data/models.json`; `COMPOGEN_MODELS_PATH` overrides it) is a capability overlay with
exact-id `models`, glob `families`, exclude patterns for non-text models (ASR, TTS, OCR, ...) and the default
models (generation and judge `qwen3.5-9b`, embeddings `embeddinggemma-2`; env `DEFAULT_*_MODEL`). Unknown
served models get conservative capabilities and `unverified: true`; if the endpoint is unreachable the overlay
entries are listed with `available: false`. The judge, embedding and structural-similarity metrics are
**provisional** with these defaults (the ICSA calibrations cover Qwen3-Embedding-4B with sentence-transformers
and the ICSA judges only). API models are offered only when their key is set (static allow-list in
`models.json`). The in-process clients
(`LlamaCPPClient`, `LlamaServerManager`, sentence-transformers `CodeEmbedding`) remain for the ICSA replication CLI.

The capabilities of the served models are verified by a live probe (`uml_generator.domains.capability_probe`):
each model is asked what it can really do (chat, system prompt, tool calls, thinking and whether
`chat_template_kwargs.enable_thinking` controls it, grammar-constrained decoding, the raw text-completion
format, embeddings) plus the context length the endpoint reports, and the results are written back into
`models.json` as verified entries carrying a `probe` block (when, served-by, observations). Run it on purpose
with `uml-probe-models` (`--dry-run`, `--models IDS`, `--all`, `--path`, `--timeout`) and commit the overlay,
or let the API probe at startup with `COMPOGEN_MODEL_PROBE=on` (models with missing information only) / `all`
(every local model). Probing loads models into VRAM one at a time -- llama-swap evicts the loaded one -- so run
it while the endpoint is idle; models that cannot load are recorded as `load_failed` and retried at most once a
day, and ids that are not OpenAI chat models (HTTP 404, e.g. a forced aligner) are added to
`discovery.exclude_patterns`.

Check an endpoint with the smoke test (it never prints secrets or the endpoint URL):

```bash
PYTHONPATH=src python script/smoke_test_llm_endpoint.py --chat-model qwen3.5-9b --embedding-model embeddinggemma-2
```

### Running the services

The interactive backend is a set of thin FastAPI apps on top of the core package (the MCP server is a
FastMCP app). In Docker they run behind the web app (see [`../Docker/README.md`](../Docker/README.md)); for
development they can run directly from `backend/` with the URLs of `../.env.example`:

| Service | Command | Port | Docs |
|---|---|---|---|
| `api` (gateway: auth, users, data, feedback, rate limits, routing) | `uvicorn uml_generator.services.api.app:app --port 8000` | 8000 | [`docs/m5_gateway.md`](docs/m5_gateway.md) |
| `generation` (prompting matrix, direct / agentic generation, SSE) | `uvicorn uml_generator.services.generation.app:app --port 8001` | 8001 | [`docs/m1_prompting.md`](docs/m1_prompting.md) |
| `evaluation` (8 metrics, heuristics, calibration registry, π) | `uvicorn uml_generator.services.evaluation.app:app --port 8002` | 8002 | [`docs/m3_evaluation.md`](docs/m3_evaluation.md) |
| `search` (BM25, kNN, structural re-rank; index built at startup) | `uvicorn uml_generator.services.search.app:app --port 8003` | 8003 | [`docs/m2_search.md`](docs/m2_search.md) |
| `mcp` (agent tools over streamable HTTP at `/mcp`) | `uvicorn uml_generator.services.mcp.app:app --port 8004` | 8004 | [`docs/m4_mcp.md`](docs/m4_mcp.md) |

The gateway needs PostgreSQL (`DATABASE_URL`; SQLite works for tests) and optionally Redis for the rate
limits; search uses Elasticsearch (`ELASTICSEARCH_URL`) or an in-memory backend. Every service has
`GET /health`. All LLM calls go to `LLAMA_CPP_BASE_URL` or the provider APIs (remote only).

#### Legacy single-process API (`uml-api`)

To start the original backend HTTP API server for interactive diagram generation and evaluation:

```bash
uml-api
```

Once started, the API serves endpoints for diagram generation (standard and agentic modes), syntax validation, and automated evaluation metrics.

### Tests

```bash
pytest tests/   # from backend/
ruff check .    # lint (lenient config in pyproject.toml: only bug-catching rules)
```

Live tests against the LLM endpoint are opt-in (`COMPOGEN_LIVE_TESTS=1`; the owner's endpoint is reachable
from the KIT network only) and skip otherwise. CI
([`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs ruff and pytest on Python 3.12.

`tests/prompt_golden_test.py` checks that the generation prompts with CoT, RAG and agentic mode off are
byte-identical to the ICSA ones (golden files in `tests/golden/prompts/`, regenerated from the `dev-icsa`
templates by `tests/golden/make_prompt_goldens.py`).

---

## Datasets

The framework uses two datasets of informal software specifications and corresponding expert-designed PlantUML component diagrams, located in `resources/data/`.

| Dataset | Specs | Diagrams | Diagram variants | Source |
|---|---|---|---|---|
| **SE II Exams** | 13 | 26 | 78 | M.Sc. Software Engineering course exam traces |
| **LiSSA** | 4 | 4 | 1 | Architecture documentation from open-source systems (bbb, ms, teammates, teastore) |

The SE II Exams dataset extends prior work by adding an alternative base diagram per specification and automatically generating structural variants via element reordering, synonym replacement, and their combination — increasing structural diversity while preserving semantic consistency.

The LiSSA dataset was adapted from a traceability link recovery benchmark by rephrasing architectural documentation as informal specifications and converting diagrams to PlantUML.

### PlantUML subset

The project uses a restricted, standardized subset of PlantUML component diagram syntax:

```
[Component Name] --   Interface_Name_I   // Exposes
[Component Name] --(  Interface_Name_I   // Requires
```

Naming conventions: `Title Case` for components, `Pascal_Snake_Case` suffixed with `_I` for interfaces.

---

## Running Experiments

### Diagram Generation

Run generation with self-hosted models (via Llama.cpp):

```bash
uml-experiment
```

Run generation with remote API providers:

```bash
uml-remote-experiment          # Generic remote
uml-remote-experiment-gemini   # Gemini
uml-remote-experiment-mistral  # Mistral
uml-remote-experiment-chatgpt  # OpenAI ChatGPT
```

Experiments are stored under `experiments/groups/{group_id}/runs/`. Execution is **resumable** — already-completed runs are skipped automatically.

Each Llama.cpp run records which model file was actually loaded (`generation_info` in `experiment.json`, with the file's own metadata such as `general.name`). Check a finished generation before evaluating it:

```bash
python -m uml_generator.tools.check_generation_integrity   # uml-check-generations
```

It fails if a run was served by a different model file than requested, or if different models produce identical output for most configurations, and warns about runs without recorded model identity and outputs containing `<think>` traces.

> **Local runs generated before 2026-05-04 are invalid.** Until then, the Llama.cpp client loaded the first requested model and reused it for every later configuration, so all self-hosted "models" were in fact the same model. Regenerate them (see below).

#### Re-running the self-hosted generations

A run counts as completed when a complete run folder exists on disk, so moving run folders away makes them run again. Evaluations are redone for runs whose diagram is newer than the evaluation, and result extraction keeps the most recent evaluation.

1. **Smoke test first**, from a *separate checkout* (the runners use `./experiments` and `./evaluations` relative to the working directory; the tool refuses to run next to other experiments). It generates with 4 local models and Mistral on 3 items, 1 seed and part of the prompt settings (96 + 12 generations), checks the generations, runs every evaluation stage with local and Mistral judges only (Gemini and OpenAI are never called), and exports `smoke_eval.csv`:

   ```bash
   git clone <repo> smoke && cd smoke/backend && pip install -e .
   ln -s /path/to/models models                          # GGUF files (./models/<model>.gguf)
   export COMPOGEN_ENV_FILE=/path/to/.env                # .env: Mistral API key
   python -m uml_generator.tools.run_smoke_test                    # uml-smoke-test
   python -m uml_generator.tools.run_smoke_test --skip-mistral     # no API calls at all
   python -m uml_generator.tools.run_smoke_test --stages llm export  # resume from a stage
   ```

   Subset options: `--local-models`, `--items`, `--seeds`, `--few-shots`.

2. **Full run**, in the main checkout: move the old local runs out, regenerate, check, then re-run the evaluations:

   ```bash
   mkdir -p experiments_archive && mv experiments/groups/llamacpp__* experiments_archive/
   python -m uml_generator.tools.run_experiments
   python -m uml_generator.tools.check_generation_integrity
   ```

   Then run the evaluation stages. For the LLM judges, re-judge only the new local diagrams: running the remote judges' usual tools would also re-judge (and pay again for) every remote generation in the folder.

   ```bash
   python -m uml_generator.tools.run_llm_eval                   # local judges (their own model families)
   python -m uml_generator.tools.run_llm_eval_remote_on_local   # Gemini, OpenAI, Mistral on llama.cpp generations only
   ```

### Evaluation

Run individual evaluation metrics:

```bash
uml-syntax-check           # PlantUML parse rate (intrinsic syntactic)
uml-code-bleu              # CodeBLEU score (extrinsic syntactic)
uml-embeddings             # Compute and store code embeddings
uml-graph-similarity       # Graph-based structural overlap (extrinsic)
uml-graph-similarity-mask  # Graph overlap with embedding-based node matching
uml-llm-eval               # LLM-based correctness classification
```

Evaluation results are stored under `evaluations/{evaluator_name}/`. Like generation, evaluation runs are resumable.

### Metric Calibration

Calibration derives binarization thresholds for continuous metrics using k-fold cross-validation with bootstrapping:

```bash
uml-similarity-calibration
uml-embeddings-calibration
uml-llm-eval-calibration
uml-code-bleu-calibration
```

### Extracting Results

```bash
uml-results   # Aggregate evaluation results into CSV files under results/
```

### Results Archive

The results reported in the paper are shipped as `results.tar.gz`. The `results/` directory itself is
not version-controlled. Extract the archive in the repository root before running the analysis
notebooks or the aggregation tools:

```bash
tar xzf results.tar.gz   # creates results/
```

| Directory | Content |
|---|---|
| `results/data/` | Raw generation runs per model configuration (prompt, generated diagram, status, timing) |
| `results/generation/` | Aggregated evaluation CSVs: syntax, embeddings, LLM judges, graph similarity, heuristics, timing |
| `results/evaluation/` | Metric-calibration CSVs: thresholds and classifier performance |
| `results/data_analysis/` | Text-complexity measures of the specifications |
| `results/survey/` | LimeSurvey export of the human-evaluation responses |
| `results/icsa2027/` | Tables and figures of the paper |

The paper's numbers and figures are produced by `notebooks/icsa2027_analysis.ipynb` and
`notebooks/icsa2027_human_evaluation.ipynb`. Each notebook writes its outputs to
`results/icsa2027/`. Run the notebooks from inside `notebooks/` because they use paths relative to
that directory, such as `../results/`. Both notebooks are kept as percent-format scripts
(`notebooks/icsa2027_*.py`). After editing a script, regenerate its notebook with:

```bash
python script/py_to_ipynb.py notebooks/icsa2027_analysis.py notebooks/icsa2027_analysis.ipynb
```

### ICSA artifact check

One command checks the artifact without any model or API key:

```bash
pip install -r requirements/analysis.txt   # once
make icsa-check                            # from the repository root (= python script/icsa_check.py here)
```

It (a) runs the prompt regression goldens (`tests/prompt_golden_test.py`, `prompt_builder_test.py`,
`m1_prompt_matrix_test.py`, `m3_equivalence_test.py`: prompts with CoT, RAG and agentic mode off and the judge
prompts are byte-identical to the ICSA ones) and (b) extracts `results.tar.gz` into a temporary directory (the
working tree's `results/` is not touched), runs `notebooks/icsa2027_analysis.py` and
`icsa2027_human_evaluation.py` there as scripts and compares every regenerated `results/icsa2027/*.csv` /
`summary.json` with the shipped one (numbers within a relative tolerance of 1e-9; `--tolerance`, `--keep`).
Last result: all 31 outputs match (14 files differ only in the last printed float digit, below 1e-13).

The generation side (`run_smoke_test`: in-process llama.cpp with 4 local GGUF models + Mistral, every
evaluation stage) needs the models and a Mistral key. From the repository root, it runs in a clean clone of
the committed `HEAD` (see "Re-running the self-hosted generations"):

```bash
make icsa-smoke MODELS_DIR=/path/to/gguf/models     # SMOKE_DIR (default /tmp/compogen-smoke), SMOKE_ARGS="--skip-mistral"
```

### Human Evaluation Survey

Turns the comparison triplets of `resources/human_evaluation/data/` (specification + two diagrams
each, prepared by `notebooks/human_evaluation.ipynb`) into a LimeSurvey questionnaire: a survey
structure file plus a resource archive with the diagram renderings, written to
`resources/human_evaluation/limesurvey/`.

```bash
uml-build-survey                  # Structure file + resource archive, imports on any account
uml-build-survey --images embed   # ... or one self-contained file, superadmin accounts only
```

See `resources/human_evaluation/limesurvey/README.md` for the import steps and for the mapping from
exported responses back to `ground_truth.csv`.

---

## Evaluation Metrics

Metrics are organized along two dimensions: **syntactic vs. semantic** quality, and **intrinsic vs. extrinsic** evaluation.

| Dimension | Type | Metric |
|---|---|---|
| Syntactic | Intrinsic | Parse rate (PlantUML grammar conformance) |
| Syntactic | Extrinsic | CodeBLEU structural similarity with reference diagrams |
| Semantic | Intrinsic | Specification–artifact embedding similarity (Qwen3-Embedding-4B/8B) |
| Semantic | Intrinsic | LLM-based correctness classification w.r.t. specification |
| Semantic | Extrinsic | Reference–artifact embedding similarity |
| Semantic | Extrinsic | LLM-based classification w.r.t. specification and reference |
| Semantic | Extrinsic | Graph-based semantic-aware approximate structural matching |

Continuous metrics are binarized via calibrated thresholds and interpreted as **probabilistic classifiers**, enabling a unified estimate of the proportion of correctly generated diagrams corrected for false positive and negative rates:

$$\pi = \frac{\text{PPV} - \text{FPR}}{\text{TPR} - \text{FPR}}$$

---

## Models

### Self-Hosted (via Llama.cpp)

| Model | Type | Sizes |
|---|---|---|
| Gemma 3 | Pre-Trained | 4B, 12B, 27B |
| Gemma 3 | Fine-Tuned (Instruction) | 4B, 12B, 27B |
| Qwen 3 | Pre-Trained | 4B, 8B, 14B, 32B |

Self-hosted models use 4-bit quantization (`Q4_0` for Qwen 3, `Q4_K_M` for Gemma 3) and support **Grammar-Constrained Decoding (GCD)** to enforce PlantUML syntax at the token level.

### Remote API

| Model | Provider |
|---|---|
| ChatGPT 5.2 (2025-12-11) | OpenAI |
| Gemini 3 Flash Preview | Google DeepMind |
| Mistral Large 2512 | Mistral AI |

Remote models use **Grammar Prompting (GP)** — grammar rules included in the system prompt — since GCD is not available via API.

---

## Key Findings

**RQ1 — Do the metrics capture diagram quality?**
Embedding-based metrics achieve near-perfect F₁ in the intrinsic setting (~99%). LLM-based classifiers are the most effective overall (>85% F₁ with large models) but are model-dependent. CodeBLEU shows limited effectiveness (~30% F₁). Combining complementary metrics is necessary for reliable quality assessment.

**RQ2 — What is the effectiveness of LLMs?**
Large API-based models (Gemini, GPT, Mistral) achieve ~60–65% estimated correctness. Self-hosted models are competitive in the 10–20B range. Pre-trained models consistently outperform fine-tuned instruction variants at smaller scales. Even the best models exhibit residual errors in structural fidelity.

**RQ3 — What is the cost?**
Self-hosted models generate diagrams in a few seconds per item with predictable latency. API models are slower and less predictable, with higher per-item cost. Generation time is largely independent of few-shot count due to caching.

**RQ4 — What configurations matter?**
Grammar-based constraints (GCD and GP) and few-shot learning (especially 0→1 shot) substantially improve correctness with negligible impact on generation time. Model size improves performance but introduces a cost trade-off. Fine-tuning degrades parse rate in smaller Gemma models.

---

## Repository Structure

```
resources/
├── data/
│   ├── se2_exams/          # SE II Exams specifications and diagrams
│   └── lissa/              # LiSSA system specifications and diagrams
├── human_evaluation/
│   ├── data/               # Comparison triplets and ground truth (human_evaluation.ipynb)
│   └── limesurvey/         # Survey built from the triplets (uml-build-survey)
└── prompt/                 # Jinja2 prompt templates and GBNF grammar
src/uml_generator/
├── api/                    # Legacy single-process HTTP API (uml-api)
├── services/               # FastAPI / MCP apps: api (gateway), generation, evaluation, search, mcp
├── gateway/                # Gateway persistence (SQLAlchemy models, Alembic migrations), auth, rate limits
├── evaluation_api/         # Evaluation engine behind the evaluation service (metrics, jobs, calibrations)
├── search/                 # Search backends (Elasticsearch, in-memory), indexing, structural re-rank
├── data/                   # Packaged model catalog overlay (models.json)
├── domains/                # Data models (ModelConfig, Experiment, contracts, capabilities, constraints)
├── inference/              # LLM client abstraction (Llama.cpp, OpenAI, Gemini, Mistral)
├── prompts/                # Prompt builders, few-shot selection, Jinja2 environment
├── evalutation/            # PlantUML parser, graph similarity, embeddings, CodeBLEU
├── runners/                # Experiment and evaluation orchestration
├── storage/                # JSON persistence, plan registry for resumable runs
├── presets/                # Pre-built generation and evaluation workflows
└── tools/                  # CLI entry points (run_*/  __main__.py)
experiments/                # Generated diagram outputs
evaluations/                # Evaluation results
results.tar.gz              # Archived results (extract to obtain results/, see "Results Archive")
results/
├── data/                   # Raw generation runs per model configuration
├── generation/             # Aggregated CSVs: syntax, embeddings, LLM, timing
├── evaluation/             # Calibration CSVs: thresholds and classifier performance
├── data_analysis/          # Text-complexity measures of the specifications
├── survey/                 # Human-evaluation survey export
└── icsa2027/               # Paper tables and figures (icsa2027_*.ipynb)
notebooks/                  # Analysis and visualization notebooks
docs/                       # Service documentation (m1_prompting, m2_search, m3_evaluation, m4_mcp, m5_gateway)
script/                     # Experiment launchers, notebook conversion (py_to_ipynb.py), ICSA check (icsa_check.py)
```

---

## Tests

```bash
pytest tests/
pytest tests/plantum_parser_test.py -v                                    # specific file
pytest tests/plantum_parser_test.py::test_parse_simple_component -v       # single test
```

---

## Citation

```bibtex
TBD
}
```

<!--
GitLab project template sections (kept for reference, not yet filled in):

## Integrate with your tools

- [ ] [Set up project integrations](https://gitlab.kit.edu/kit/kastel/sdq/stud/abschlussarbeiten/bachelorarbeiten/ba_marcodemartino/-/settings/integrations)

## Collaborate with your team

- [ ] [Invite team members and collaborators](https://docs.gitlab.com/ee/user/project/members/)
- [ ] [Create a new merge request](https://docs.gitlab.com/ee/user/project/merge_requests/creating_merge_requests.html)
- [ ] [Automatically close issues from merge requests](https://docs.gitlab.com/ee/user/project/issues/managing_issues.html#closing-issues-automatically)
- [ ] [Enable merge request approvals](https://docs.gitlab.com/ee/user/project/merge_requests/approvals/)
- [ ] [Set auto-merge](https://docs.gitlab.com/user/project/merge_requests/auto_merge/)

## Test and Deploy

Use the built-in continuous integration in GitLab.

- [ ] [Get started with GitLab CI/CD](https://docs.gitlab.com/ee/ci/quick_start/)
- [ ] [Analyze your code for known vulnerabilities with Static Application Security Testing (SAST)](https://docs.gitlab.com/ee/user/application_security/sast/)
- [ ] [Deploy to Kubernetes, Amazon EC2, or Amazon ECS using Auto Deploy](https://docs.gitlab.com/ee/topics/autodevops/requirements.html)
- [ ] [Use pull-based deployments for improved Kubernetes management](https://docs.gitlab.com/ee/user/clusters/agent/)
- [ ] [Set up protected environments](https://docs.gitlab.com/ee/ci/environments/protected_environments.html)

## Installation
Within a particular ecosystem, there may be a common way of installing things, such as using Yarn, NuGet, or Homebrew. However, consider the possibility that whoever is reading your README is a novice and would like more guidance. Listing specific steps helps remove ambiguity and gets people to using your project as quickly as possible. If it only runs in a specific context like a particular programming language version or operating system or has dependencies that have to be installed manually, also add a Requirements subsection.

## Support
Tell people where they can go to for help. It can be any combination of an issue tracker, a chat room, an email address, etc.

## Contributing
State if you are open to contributions and what your requirements are for accepting them.

For people who want to make changes to your project, it's helpful to have some documentation on how to get started. Perhaps there is a script that they should run or some environment variables that they need to set. Make these steps explicit. These instructions could also be useful to your future self.

## Authors and acknowledgment
Show your appreciation to those who have contributed to the project.

-->
