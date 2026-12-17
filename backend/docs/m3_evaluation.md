# M3 — Evaluation service

Service: `uvicorn uml_generator.services.evaluation.app:app` (FastAPI, remote LLM/embedding access only;
torch is used only for the graph-matching math). Core code: `src/uml_generator/evaluation_api/`.

## Layout

| Module | Role |
|---|---|
| `evalutation/single_diagram.py` | Pure primitives shared with the ICSA presets: `check_syntax`, `codebleu_score`, `embedding_similarity`, `parse_graph`, `graph_similarity_mask/score`, `heuristics_of`. The syntax, CodeBLEU and graph presets call them (extraction only, batch behaviour unchanged). |
| `evaluation_api/metrics.py` | `evaluate_<metric>(spec, candidate, reference, cfg)` for the 8 metrics. |
| `evaluation_api/engine.py` | Input resolution, calibration (threshold, decision, π), concurrency, timeouts, caches, async jobs. |
| `evaluation_api/graph_pool.py` | Graph similarity with the two matching directions in spawned worker processes (identical scores). |
| `evaluation_api/judges.py` | Remote judges (llama.cpp endpoint or provider APIs) with the ICSA prompt, grammar and decoding. |
| `evaluation_api/calibration_fit.py` | Port of the k-fold × bootstrap fit of `notebooks/calibration.ipynb`. |
| `evaluation_api/recalibration.py`, `tools/run_remote_calibration` | Recalibration for a remote backend. |
| `tools/import_icsa_calibrations` | Rebuilds the ICSA calibration sets and expert medians from `results/`. |
| `tools/import_calibrations` | Lists/validates the shipped registry (idempotent; for the Docker init job). |
| `inference/llm_evaluator.py` | `LLMEvaluator.build_request` / `judge` (single diagram; `__call__` delegates). |
| `presets/evaluation/llm_judge_configs.py` | Judge configs and prompt builders, extracted (no inference-client imports). |

## API

- `GET /v1/metrics` — metrics, mode, requirements, calibration status for the catalog's default judge and
  embedding model, `calibrated_models` per metric (valid for `llamacpp-gguf`), calibration sets.
- `POST /v1/evaluate` — body `EvaluationRequest` (`candidate`, `specification` or `source_item_id`,
  `reference` = `{item_id[, diagram_id]}` or `{text}`, `metrics` (default suite), `judge_model`,
  `embedding_model`, `heuristics` = `default` | `all` | list, `options.graph_similarity_steps`,
  `options.metric_timeout_seconds`). Returns `EvaluationReport`. With `Accept: text/event-stream` it
  streams `EvaluationEvent`s instead (same frames as generation): `started` (`metrics`), one `metric`
  (`MetricResult`) per metric as soon as it finishes, in completion order (a timed-out metric is reported
  as an error result), then one `report` with the full report in request order, or `error`. Input errors
  are still a 422 before the stream starts. The gateway relays the stream unchanged; the Evaluate page
  uses it to show metrics as they are computed.
- `POST /v1/evaluate/{metric}` — one metric (`MetricResult`).
- `POST /v1/evaluate/jobs` (202) + `GET /v1/evaluate/jobs/{id}` — asynchronous run without timeouts
  (in-memory, finished jobs expire after 1 h).
- `GET /v1/calibrations` — calibration sets with entries (each with `calibration_status` `calibrated` /
  `stale`, `calibration_reason`) and `current_dataset_version`; `POST /v1/calibrations/pi` — aggregate π over a
  list of decisions or an acceptance rate (409 when the calibration is `stale`).

Per metric (`MetricResult`): `raw_value`, `threshold`, `decision`, `pi`, `calibration_id`,
`calibration_backend`, `calibration_status`, `calibration_reason` (set when `stale`), `provisional`, `model`, `heuristics` (name, value, direction,
expert median, label, category, strict), `details` (TPR/FPR/precision/F1, calibration version,
`per_reference`, `reference_id`, judge `raw_response`, `steps`, `elapsed_ms`, timeout flag, notes).
Invalid input (unknown item/diagram, non-base reference, unknown heuristic, candidate/reference over 50k or
specification over 100k characters) → 422. Error messages and logs are redacted (no endpoint URLs/hosts/keys).

Rules:
- Reference item without `diagram_id`: the candidate is compared with every base diagram and the best
  score / any acceptance is reported (ICSA analysis rule; `per_reference` lists all).
- Extrinsic metrics without reference → `skipped`; intrinsic semantic metrics without spec → `skipped`.
- Judge answers that cannot be parsed count as rejections (`details.unparsed_response`), as in ICSA.
- An unparseable candidate: syntax `false`, heuristics `error`, graph similarity `null`; embeddings and
  judges still score the extracted text (as in the batch presets).
- Default suite: syntax, embedding_spec, llm_judge_spec, embedding_reference, llm_judge_reference,
  graph_similarity, heuristics (CodeBLEU only on request: not selected in the paper).

## Calibration registry

Shipped as package data `src/uml_generator/data/calibration_<id>.json` (covered by the existing
`"uml_generator.data" = ["*.json"]` package-data glob, so no `pyproject.toml` change) plus
`heuristics_expert_medians.json` (medians of the 109 expert `base` diagrams, all and per dataset).
Loaded by `domains/contracts/evaluation.py` (`CALIBRATIONS`, `find_calibration`, `calibration_status`).

Lookup key: (metric, mode, model, backend, dataset). The service always uses backend `llamacpp-gguf` and
dataset `all`. For embedding-based metrics the backend must match (an `st-hf` threshold is never applied
to remote scores); judge calibrations without backend match any backend. No entry → `provisional`: raw
score only (no threshold, decision for continuous metrics, or π; judges keep their binary answer).
Graph similarity with reduced steps is always `provisional`.

### Provenance and stale calibrations

Every entry records `model_identity`, `dataset_version` and `code_version` (plus `model`/`backend`); a set
may carry a `provenance_note`.

- **Dataset version** (`storage/dataset_version.py`, `dataset_version(items)` / `current_dataset_version()`):
  `ds1-<sha256[:16]>` over every dataset item (sorted): specification text and every diagram — base diagrams
  and calibration variants — as `(version, tag, content)`. The calibration pairs and labels are built by the
  presets from these roles (`base_0`, `rename_1`, …), so the hash covers them through the roles; the constant
  `CALIBRATION_PAIRS_RULES` is hashed too and must be bumped when the pair/label construction changes. The
  search indexer uses the same function.
- **Model identity** (`domains/model_identity.py`): from the endpoint's `GET /v1/models` entry of the model
  (llama-swap / llama-server): `served_model`, `file` (basename only), `quantization` (reported or parsed from
  the file name, e.g. `Q4_K_M`), `n_params`, `size_bytes`, `n_embd`, `n_vocab`, `n_ctx_train`. `created`,
  `owned_by` and the server build are not part of it. llama-swap's own list has ids only, so an entry without a
  file is completed from the model's llama-server through llama-swap's pass-through
  (`/upstream/<model>/v1/models` → `meta`, `/upstream/<model>/props` → `model_path`); this starts the model if
  it isn't loaded (only the judge / embedding models are asked). `COMPOGEN_MODEL_IDENTITY_UPSTREAM=0` turns it
  off. Cached 5 min per model (failures 1 min); unknown when the endpoint is unreachable. API judges and the ICSA in-process calibrations have no identity (`null`).
- **Rule.** At lookup (engine, `GET /v1/metrics`, `GET /v1/calibrations`) the entry is `stale` when its dataset
  version differs from the current one, or its model identity differs from the served one on a field both
  identities know. An unknown value on either side is never compared (no false stale). Stale → raw score,
  `threshold`/`pi` null, no decision from the threshold (judges keep their own binary answer),
  `calibration_reason` (e.g. `dataset version changed (ds1-… -> ds1-…); recalibration needed`),
  `details.stale_threshold`.
- **Backfill.** `llamacpp-gguf-*`: dataset version of the current data (`resources/data` is unchanged since
  2026-11-05, before the 2026-11-27 run), code version `05d9fb2` (parent of the commit that added them), model
  identity `null` (not recorded at the time; the endpoint is not reachable to backfill it — recalibrating
  records it). ICSA sets: dataset version `null`: the data changed after the ICSA run of 2026-10-06
  (specifications edited/added on 2026-11-05, commits `6095356`, `5e3486c`), so the run's inputs can't be
  hashed; code version and model identity unknown (see each set's `provenance_note`).
- `run_remote_calibration` writes all three fields on new entries.

**Stale results in the UI.** A stale LLM judge still returns its own yes/no verdict (`decision`), with
`threshold`/`pi` null; other stale metrics return only the raw score. The verdict is not a calibrated
classifier decision, so the frontend metric report (`MetricReport.svelte`, `src/lib/evaluation/calibration.ts`)
labels it "uncalibrated verdict (stale calibration)" (raw scores: "uncalibrated score", "Raw value
(uncalibrated)") and shows the `calibration_reason` with a note that recalibration is needed.

Sets: `icsa2027-codebleu`, `icsa2027-embedding` (st-hf; embedding metrics + structural with the
Qwen3-Embedding-4B mask), `icsa2027-llm-judge` (13 judges), `llamacpp-gguf-embedding-embeddinggemma-2`,
`llamacpp-gguf-judge-qwen3.5-9b`.

π = clip((rate − FPR)/(TPR − FPR), 0, 1) (Rogan–Gladen, `rogan_gladen` in `icsa2027_analysis.py`; the
"PPV" of PLAN §2.5 is the observed acceptance rate). **Per diagram** the rate is 0 or 1, so `pi` equals the
decision (0/1, clipped); it is reported for completeness. **Aggregate** π (the meaningful estimate of the
share of correct diagrams) is computed over a set of decisions with `POST /v1/calibrations/pi`.

The ported fit reproduces every ICSA threshold, TPR and FPR exactly from the stored calibration matrices
(`tests/m3_calibration_test.py`, skipped when `results/` is not extracted).

## Automatic recalibration (service)

`evaluation_api/autocalibration.py`. At startup and every `COMPOGEN_AUTO_CALIBRATION_INTERVAL_SECONDS` (default
600) the evaluation service checks, in a background thread, the calibrations of the catalog's default embedding
model (embedding metrics, then graph similarity) and default llama.cpp judge. A kind is recalibrated (with the
functions below) only when its configuration changed: no `llamacpp-gguf` entry for the model, an entry is
`stale` (served model identity or dataset version changed), an entry has no recorded model identity /
dataset version, or its recorded identity lacks fields the served model reports now. Otherwise nothing runs. A judge calibrated by an ICSA set (backend-independent, found first)
and API judges are left alone; when the served identity is unknown (endpoint unreachable) the check waits for
the next interval.

- Output: `COMPOGEN_CALIBRATION_DIR` (compose: volume `calibrations` at `/data/calibrations`). Its
  `calibration_<id>.json` files replace the shipped files of the same name at load time
  (`load_calibration_sets`); before the first write the shipped set is copied there, so the other entries of
  the set are kept. The registry is reloaded in-process (`reload_calibrations`): new thresholds apply without
  a restart. Shipped package data is never written. Unset → automatic recalibration off.
- Raw caches (judge answers, structural cells, embedding vectors) live in `<dir>/work/<kind>-<model>-<fingerprint>`
  and the embedding cache key includes the fingerprint (model, served identity, dataset version): an
  interrupted run resumes after a restart, a changed model never reuses old scores. A file lock keeps two
  processes from calibrating the same directory.
- Status: `GET /health` → `details.auto_calibration` (`state`: `checking`, `calibrating` (+ `current`),
  `up_to_date`, `waiting`, `error`; per-task status and reason). Until a stale kind is recalibrated it is
  reported stale; entries without provenance keep being applied meanwhile.
- `COMPOGEN_AUTO_CALIBRATION=0` turns it off; `COMPOGEN_AUTO_CALIBRATION_CONCURRENCY` (default 4) sets the
  concurrent judge calls / graph pairs. The first run with the shipped sets (no model identity recorded)
  recalibrates everything: about 50 min, mostly graph similarity, sharing the CPU with requests.

## Recalibration (`llamacpp-gguf`)

```bash
python -m uml_generator.tools.run_remote_calibration estimate
python -m uml_generator.tools.run_remote_calibration embedding  --embedding-model embeddinggemma-2
python -m uml_generator.tools.run_remote_calibration structural --embedding-model embeddinggemma-2 --concurrency 4
python -m uml_generator.tools.run_remote_calibration llm        --judge-model qwen3.5-9b --concurrency 4
```

Same pairs/cases as ICSA (supports identical to the ICSA CSVs), same fit; resumable caches in `--work-dir`.
Results (2026-11-27, dataset `all`, out-of-fold):

| Metric | Model | Threshold | TPR | FPR | F1 | ICSA reference (F1) |
|---|---|---|---|---|---|---|
| embedding_spec | embeddinggemma-2 | 0.7589 | 0.807 | 0.017 | 0.807 | Qwen3-Emb-4B 0.850 |
| embedding_reference | embeddinggemma-2 | 0.8623 | 0.671 | 0.066 | 0.650 | Qwen3-Emb-4B 0.745 |
| graph_similarity | embeddinggemma-2 mask, 5000 steps | 0.4848 | 0.519 | 0.058 | 0.558 | Qwen3-Emb-4B 0.587 |
| llm_judge_spec | qwen3.5-9b (text prompt) | — | 0.927 | 0.038 | 0.783 | Qwen3-8B 0.621 |
| llm_judge_reference | qwen3.5-9b (text prompt) | — | 0.689 | 0.004 | 0.793 | Qwen3-8B 0.891 |

Cost: embeddings < 1 min; structural 547 pairs, estimated 26.5 min, ran in 39 min (4.3 s/pair wall with 4
concurrent pairs × 2 worker processes, CPU shared with other jobs); judge 2756 cases, 6.5 min
(0.14 s/case wall, 4 concurrent).

Judge prompt format: llama.cpp judges follow the ICSA rule of `make_local_family_eval_config` (chat prompt for
instruction-tuned `-it-` models, text otherwise), so the ICSA judge calibrations (backend-independent) stay
valid for the same models served remotely; qwen3.5-9b uses the text prompt. `--prompt-format` /
`make_judge(prompt_format=...)` override it (not calibrated). Thinking is disabled; the GBNF `A: True|False.` grammar is sent.

## Equivalence with ICSA

- `tests/m3_equivalence_test.py`, 24 seeded ICSA generated diagrams (all hosts, valid and invalid,
  `tests/golden/m3_icsa_sample.json`): syntax decision + error message, CodeBLEU (both base references),
  and all ~70 heuristics equal the stored `results/generation/*.csv` values; the judge prompt rendered by
  the single-diagram path is byte-identical to two stored ICSA prompts (Qwen3-14B, intrinsic/extrinsic).
- Embeddings with the in-process ICSA embedder (st-hf Qwen3-Embedding-4B, 4-bit on GPU; evidence script,
  not a unit test): 69 sample pairs, 41 bit-identical, max |Δ| = 0.00098 (one fp16 ulp; batch vs single
  encoding on a 4-bit GPU model).
- Graph similarity with the same embedder: 7 of 8 sample pairs identical (at the float32 precision the batch
  preset stores), 1 differs by 0.026 (one node matched differently after the fp16 mask difference above).
- `ParallelGraphSimilarity` (worker processes) returns bit-identical scores to `GraphSimilarity`.

## Latency

Measured on the 24-core dev machine (CPU shared with other jobs). Remote calls were measured live on
2026-11-27 (qwen3.5-9b judge 0.15–0.4 s per call; embeddinggemma-2 ~0.1–0.7 s per uncached text, then
cached); the endpoint was unreachable during the final run, so the suite timing below uses the real local
computations (matching, CodeBLEU, heuristics, parsing) with a 0.3 s stand-in per judge call.

| Metric | Latency |
|---|---|
| syntax, heuristics (11 or all) | < 0.2 s |
| CodeBLEU | < 0.05 s per reference (first call imports tree-sitter) |
| embedding_spec / embedding_reference | one remote call per uncached text (~0.1–0.7 s), cached afterwards |
| llm_judge_spec / llm_judge_reference | 0.15–0.4 s per reference |
| graph similarity, 5000 steps (ICSA) | ~10–13 s per reference with the two directions in worker processes (~20–25 s single-process, up to minutes when torch threads compete for a loaded CPU); references run concurrently |
| graph similarity, 2000 steps | ~4–6 s for two references |

Default suite with a dataset reference (two expert diagrams), full steps: **13–16 s cold** (first request
also spawns the worker processes), **~0.01 s warm** (cached graph scores, judge answers and embeddings);
without a reference (intrinsic metrics only) well under 1 s plus the remote calls. The per-metric timeout
defaults to 120 s; longer runs can use the jobs endpoint, and a timed-out computation keeps running and
fills the cache.

Reduced steps (accuracy impact, 40 calibration pairs, Qwen3-Embedding-4B mask, vs the stored 5000-step ICSA
scores, threshold 0.483):

| Steps | mean abs Δ | max abs Δ | decision flips | wall s/pair |
|---|---|---|---|---|
| 500 | 0.121 | 0.492 | 12 / 40 | 0.7 |
| 1000 | 0.085 | 0.360 | 6 / 40 | 1.1 |
| 2000 | 0.046 | 0.241 | 1 / 40 | 1.9 |
| 5000 (recomputed) | 0.003 | 0.073 | 0 / 40 | 4.4 |

Reduced steps change the scores noticeably below 2000 steps, so the service keeps 5000 (the calibrated
setting) by default; `options.graph_similarity_steps` is an opt-in and marks the result provisional.

## Configuration

`COMPOGEN_EVAL_METRIC_TIMEOUT_SECONDS` (default 120), `COMPOGEN_EVAL_GRAPH_WORKERS` (graph worker
processes, default half the CPUs, max 8), `EMBEDDING_CACHE_PATH` (persistent embedding cache),
`COMPOGEN_CODE_VERSION` (reported in reports; otherwise `git rev-parse`), `COMPOGEN_CALIBRATION_DIR`, `COMPOGEN_AUTO_CALIBRATION`, `COMPOGEN_AUTO_CALIBRATION_INTERVAL_SECONDS`, `COMPOGEN_AUTO_CALIBRATION_CONCURRENCY` (automatic recalibration, above). The service needs the working
directory `backend/` (dataset and prompt templates are read from `resources/`).
