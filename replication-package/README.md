# CompoGen — ICSA 2027 artifact

Artifact of the ICSA 2027 research-track paper

> **Beyond the Boxes: Evaluating Responsibility Allocation in Architecture View Synthesis**

| | |
|---|---|
| Repository | <https://github.com/demartinomarco/CompoGen/tree/dev-icsa> (branch `dev-icsa`) |
| Archive (DOI) | Zenodo: *TODO — DOI of the archived release* |
| Paper | [`paper.pdf`](paper.pdf) (*TODO — add the camera-ready PDF*) |
| License | *TODO — see `LICENSE`* |
| Badges claimed | ROR Functional, ROR Reusable, ORO (Available), ROR-R (Results Reproduced, option 2: Level 1 reproduces every result of the paper with low effort) |
| Requirements | Linux x86-64 with Docker (recommended), or Python 3.12. Level 1 needs no GPU, no models and no API keys. |
| Skills assumed | Command line, Docker; Python for reuse |

## What the artifact is

CompoGen generates UML component diagrams (C&C structures, PlantUML) from natural-language
specifications with LLMs and evaluates them: syntactic validity, embedding similarity, CodeBLEU,
LLM judges, all calibrated on expert diagrams and corrected for their error rates, plus architecture
heuristics. The study generated **15,640 diagrams** with 13 LLMs (10 self-hosted with llama.cpp,
3 through APIs) for 17 specifications, and compared a subset with expert diagrams in a human evaluation.

The artifact contains:

| Part | Where |
|---|---|
| CompoGen source (generation, evaluation, calibration, CLI tools) | [`backend/src/uml_generator/`](../backend/src/uml_generator), overview in [`backend/README.md`](../backend/README.md) |
| Datasets: 17 specifications, 31 expert reference diagrams (+ 78 variants used for calibration) | [`backend/resources/data/`](../backend/resources/data) |
| Prompt templates and the PlantUML grammar used for grammar-constrained decoding | [`backend/resources/prompt/`](../backend/resources/prompt) |
| Human-evaluation material (comparison triplets, LimeSurvey questionnaire) | [`backend/resources/human_evaluation/`](../backend/resources/human_evaluation) |
| **Raw outputs of the study**: every generation (prompt, raw output, configuration, model file identity), every evaluation, the calibration judgements and the survey export | [`backend/results.tar.gz`](../backend/results.tar.gz) (67 MB, layout in [OUTPUTS.md](OUTPUTS.md)) |
| Analysis producing every table, figure and number of the paper | [`backend/notebooks/icsa2027_analysis.py`](../backend/notebooks/icsa2027_analysis.py), [`icsa2027_human_evaluation.py`](../backend/notebooks/icsa2027_human_evaluation.py), [`calibration.ipynb`](../backend/notebooks/calibration.ipynb) |
| Replication scripts (this folder) | [`scripts/`](scripts) |
| Docker images of the environment | [`../docker/`](../docker) |

## Getting started

1. **Install** (Docker image or native Python), then check the installation (~1 min):
   see [INSTALL.md](INSTALL.md).
2. **Reproduce the paper** from the shipped raw outputs (Level 1, ~1 min).
3. Optionally **re-run experiments**: a small slice with small models (Level 2, < 1 h with a GPU), or
   the whole study (Level 3, see [FULL_RERUN.md](FULL_RERUN.md)).

With Docker, every command below is run as `docker/run.sh cpu <command>` (or `gpu`), from the
repository root. Natively, run the commands directly (see [INSTALL.md](INSTALL.md)).

## Levels of reproduction

| Level | What is re-done | Needs | Time |
|---|---|---|---|
| **1 — Paper results** | Calibration of every metric (from the raw calibration judgements), then all tables, figures and numbers of the paper (from the raw evaluation outputs), checked against the shipped ones | CPU only | ~1 min |
| **2 — Subset re-run** | Generation with small self-hosted models on a slice of the grid, all evaluation stages, export, configuration-by-configuration comparison with the paper's results | GPU ≥ 8 GB recommended; ~13 GB of models | ~15 min on a laptop GPU (see below) |
| **3 — Full re-run** | The complete study: 15,640 generations, every evaluator and judge, calibration, analysis | GPU ≥ 24 GB, ~140 GB of models, paid API keys | days ([FULL_RERUN.md](FULL_RERUN.md)) |

### Level 1 — reproduce every result of the paper (~1 minute)

```bash
replication-package/scripts/reproduce_analysis.sh
```

The script extracts `backend/results.tar.gz` into `replication-package/work/level1/`, moves the
shipped outputs aside, and recomputes them:

1. `calibration.ipynb`: raw calibration judgements and scores (`results/evaluation/*.tar*`) →
   decision thresholds, TPR/FPR and F1 of every metric (`results/evaluation/calibration_*.csv`);
2. `data_analysis.ipynb` (text-complexity section): specifications → readability measures
   (`results/data_analysis/`); its embedding cross-similarity section is exploratory and needs a GPU, so it is skipped;
3. `icsa2027_analysis.py`: evaluation results (`results/generation/*.csv`) + calibration →
   RQ1–RQ4 tables and figures, robustness checks (`results/icsa2027/`);
4. `icsa2027_human_evaluation.py`: survey export → RQ5 tables (`results/icsa2027/`);
5. `compare_results.py`: every recomputed CSV/JSON against the shipped one (relative tolerance 1e-6).

Expected output (end):

```
5/5 files match (rtol=1e-06, atol=1e-09).
...
2/2 files match (rtol=1e-06, atol=1e-09).
...
37/37 files match (rtol=1e-06, atol=1e-09).
Level 1: all recomputed outputs match the shipped ones.
```

Figures are in `replication-package/work/level1/results/icsa2027/*.pdf`. [OUTPUTS.md](OUTPUTS.md) maps
each table, figure and number of the paper to its file. Values differ from the shipped ones only in the
last floating-point digits (different machine or library build), hence the tolerance.

### Level 2 — re-run a slice of the study with small models (< 1 hour)

```bash
replication-package/scripts/download_models.sh subset   # Qwen3-4B, Gemma 3 4B IT, Qwen3-Embedding-4B (~13 GB)
replication-package/scripts/run_subset.sh
```

Gemma models are gated on Hugging Face: accept the license on the
[model page](https://huggingface.co/google/gemma-3-4b-it-qat-q4_0-gguf) and `export HF_TOKEN=<token>`
before downloading. Without a token, use only Qwen (no token needed):

```bash
replication-package/scripts/download_models.sh Qwen3-4B-Q4_K_M Qwen/Qwen3-Embedding-4B
replication-package/scripts/run_subset.sh --local-models Qwen3-4B-Q4_K_M
```

The default slice: Qwen3-4B (plain completion) and Gemma 3 4B IT (chat) × 3 specifications
(`se2_exams/20200904`, `se2_exams/20210113`, `lissa/bbb`) × seed 21 × 0 and 2 few-shot examples × with/without
grammar prompting × with/without grammar-constrained decoding = **48 diagrams**. It is a slice of the
study grid: same prompts, decoding parameters and run ids. The stages, in `replication-package/work/subset/`:

| Stage | Does | Output |
|---|---|---|
| `generate` | generates the diagrams with llama.cpp | `experiments/groups/…` |
| `check` | checks that each run used the requested model file | report |
| `syntax`, `codebleu` | parse check, CodeBLEU against the expert diagrams | `evaluations/…` |
| `embedding` | embedding similarity with Qwen3-Embedding-4B (NVIDIA GPU only, skipped otherwise) | `evaluations/…` |
| `llm` | each model judges its own diagrams (intrinsic and extrinsic), as in the study | `evaluations/llm_binary/…` |
| `export` | converts the run into the layout of `results.tar.gz` | `results/` |
| `compare` | compares each diagram and score with the paper's for the same configuration | `comparison.md` |

`comparison.md` reports the share of byte-identical generated diagrams, the parse rates of both runs,
the differences of CodeBLEU and embedding scores and the agreement of the judges' decisions, both over
all diagrams and over the identical ones only. Generation is greedy (top-k = 1), so a diagram can only
change through floating-point differences of the hardware or llama.cpp build (the study ran on an
NVIDIA RTX PRO 6000 Blackwell); the metrics are deterministic given the diagram, so on identical diagrams
the scores and decisions should match. Exceptions are numeric: embedding similarities are computed with
4-bit models in half precision and differ by up to ~0.003 across GPUs (measured: re-embedding the shipped
diagrams on another GPU gave a mean absolute difference of 0.0002), and a judge's decision can flip when its
answer is a close call.

Measured with the CUDA image on a laptop (NVIDIA RTX 4060 Laptop GPU, 8 GB), `--local-models Qwen3-4B-Q4_K_M`
(24 diagrams): **7.3 min** in total (generation 3.7 min, LLM judging 2.6 min, embeddings 0.7 min, the rest
< 0.5 min), plus the one-time model download. The default with two models (48 diagrams) takes about twice
as long. The comparison of that run with the paper (`comparison.md`, abridged):

| | re-run | paper | agreement on the 4 identical diagrams |
|---|---:|---:|---:|
| byte-identical diagrams | 4 / 24 (16.7%) | – | – |
| parse rate | 50.0% | 45.8% | same outcome |
| CodeBLEU, mean abs. difference | 0.042 | | max 5.6e-17 |
| embedding similarity (4B), mean abs. difference | 0.02–0.03 | | max 9.8e-4 |
| self-judge decisions agreeing (extrinsic / intrinsic) | 92.5% / 70.8% | | 100% / 100% |

On a different GPU most greedy generations diverge at some token from the paper's (generated on an
RTX PRO 6000 Blackwell), so per-diagram scores differ while the aggregates stay close; wherever the
diagram is the same, every metric reproduces. Options (all stages of `pipeline.py --help`) let you shrink or grow the slice, e.g.
`--items se2_exams/20200904 --few-shots 0`, `--seeds 21 23`, `--local-models Qwen3-8B-Q4_K_M`,
`--remote-models mistral` (needs `MISTRAL_API_KEY`), `--judges self family` (adds the 27B/32B family judges).
Without an NVIDIA GPU everything runs on the CPU except the embedding stage, which is skipped;
generation and judging are then much slower, so start with a smaller slice (e.g. one item, `--few-shots 0`).

### Level 3 — re-run the whole study

```bash
replication-package/scripts/download_models.sh all
replication-package/scripts/run_full.sh
```

Hardware, API costs, stages and how to resume are in [FULL_RERUN.md](FULL_RERUN.md). The analysis at the
end runs the same notebooks as Level 1 on the new results.

## Reusing CompoGen

- Code structure and architecture, datasets and diagram conventions, metrics, CLI tools:
  [`backend/README.md`](../backend/README.md).
- The pipeline driver [`scripts/pipeline.py`](scripts/pipeline.py) shows how to run generation and
  evaluation presets programmatically on any slice of the grid; new models, prompts or datasets are added in
  `backend/src/uml_generator/presets/` and `backend/resources/`.
- [`scripts/export_results.py`](scripts/export_results.py) turns any run into flat CSV files (one row per
  diagram and comparison), independent of the notebooks.

## Contents of this folder

| File | Purpose |
|---|---|
| [INSTALL.md](INSTALL.md) | Installation (Docker / native) and installation check |
| [FULL_RERUN.md](FULL_RERUN.md) | Level 3: requirements, cost, stages |
| [OUTPUTS.md](OUTPUTS.md) | Paper element → result file → producing script |
| [models.tsv](models.tsv) | Model files: repository, pinned revision, size, SHA-256 |
| [requirements-analysis.txt](requirements-analysis.txt) | Analysis dependencies (on top of `backend/src/requirements.txt`) |
| `scripts/check_install.sh` | Installation check |
| `scripts/reproduce_analysis.sh` | Level 1 |
| `scripts/download_models.sh` (`.py`) | Download and verify models |
| `scripts/run_subset.sh`, `scripts/run_full.sh` | Level 2 and 3 (wrappers of `pipeline.py`) |
| `scripts/pipeline.py` | Pipeline driver: stages, grid slice, working directory |
| `scripts/export_results.py` | Run → result layout of `results.tar.gz` |
| `scripts/compare_results.py` | Recomputed vs. shipped outputs (Level 1) |
| `scripts/compare_subset.py` | Re-run vs. shipped results per configuration (Level 2/3) |
| `scripts/run_notebook.py` | Runs a notebook's code cells without Jupyter |

## Known limitations

- **Timing logs of the original runs** (`results/generation/gen_log.csv`, `eval_log.csv`,
  `eval_timing.csv`) are shipped for reference; a re-run measures generation time from its own plan log.
- **API models** change or disappear over time (`gpt-5.2-2025-12-11`, `gemini-3.1-flash-lite`,
  `mistral-large-2512`), and their outputs are not deterministic; their raw outputs are in `results.tar.gz`.
- The human evaluation cannot be re-run by a script: its material and raw responses are included.
