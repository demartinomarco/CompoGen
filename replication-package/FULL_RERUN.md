# Level 3 — re-running the whole study

```bash
replication-package/scripts/download_models.sh all      # ~115 GB GGUF + ~24 GB embedding models
replication-package/scripts/run_full.sh                 # resumable: re-run the same command to continue
```

or with Docker: `docker/run.sh gpu replication-package/scripts/run_full.sh`.

`run_full.sh` runs `scripts/pipeline.py --profile full` in `replication-package/work/full/` and ends with
the paper analysis on the new results (`work/full/results/icsa2027/`). The study code is used unchanged
(`backend/src/uml_generator/presets/`); `pipeline.py` only orders the stages, runs each in its own process
and selects slices of the grid.

## Requirements

| | |
|---|---|
| GPU | NVIDIA, ≥ 24 GB for the 27B/32B models (generation and LLM judges, 4-bit GGUF, 6–8 k context) and the 4-bit embedding models. The study used an NVIDIA RTX PRO 6000 Blackwell (96 GB), AMD Threadripper 9970X, 256 GB RAM. |
| Disk | ~140 GB of models, ~5 GB of runs and evaluations |
| API keys | `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY` in the repository-root `.env` (paid). Without them: `run_full.sh --remote-models` runs the self-hosted part only. |
| Hugging Face | `HF_TOKEN` with the Gemma license accepted (gated models) |

## What runs

| Stage | Study tool(s) it corresponds to | Work |
|---|---|---|
| `generate` | `uml-experiment`, `uml-remote-experiment-{chatgpt,gemini,mistral}` | 10 self-hosted models × 17 specifications × 5 seeds × 4 few-shot × 2 grammar prompting × 2 GCD = 13,600; 3 API models × 17 × 5 × 4 × 2 = 2,040 |
| `identity` | `run_identity_experiments` (`backend/script/run_calibration.sh` step 1) | expert diagrams and variants as pseudo-generations (input of calibration) |
| `check` | `uml-check-generations` | each run used the requested model file |
| `syntax`, `codebleu` | `uml-syntax-check`, `uml-code-bleu-mistral` (CodeBLEU) | CPU |
| `embedding` | `uml-embeddings` | Qwen3-Embedding-4B and -8B, specification and both expert diagrams |
| `graph` | `uml-similarity-mask`, `uml-similarity` | structural similarity (computed, not used in the paper) |
| `llm` | `uml-llm-eval`, `uml-llm-eval-{gemini,chatgpt,mistral}` | self-judging, family judges (27B/32B), API judges: ~128,000 judgements |
| `calibration` | `backend/script/run_calibration.sh` steps 2–5 | all metrics and judges on expert diagrams and their variants |
| `export` | (new) `scripts/export_results.py` | run → layout of `results.tar.gz` |
| `analysis` | notebooks | `calibration.ipynb`, `icsa2027_analysis.py`, `icsa2027_human_evaluation.py` |

## Duration and cost

Generation time measured in the study (`results/generation/gen_timing.csv`, sum over all diagrams):
self-hosted models 18.5 GPU hours in total (median per diagram 2.1 s for Qwen3-4B to 8.4 s for Qwen3-32B);
API models, generated one request at a time, 1.4 s (Gemini) to 14 s (Mistral) median per diagram,
≈ 5 hours for the three. Evaluation was not timed end to end; the LLM judges dominate it
(~128,000 judgements, each a prompt of a few thousand tokens with a one-word answer), followed by the
embedding models. Plan for several days on one GPU, and API costs for ~2,040 generations plus
the API judgements of all 15,640 diagrams and of the calibration set.

## Partial re-runs

`pipeline.py` accepts the grid and stage options of the subset profile with the full defaults, so a
large slice is a combination of them, e.g.:

```bash
run_full.sh --remote-models                                # self-hosted models only, no API calls
run_full.sh --local-models Qwen3-4B-Q4_K_M Qwen3-8B-Q4_K_M --remote-models --skip calibration
run_full.sh --stages export analysis                       # re-export and re-analyse an existing run
python replication-package/scripts/compare_subset.py --run replication-package/work/full/results \
       --shipped replication-package/work/shipped/results  # per-configuration comparison with the paper
```

Without the `calibration` stage, the analysis uses the shipped calibration archives (it says so).
The human-evaluation survey export and the text-complexity measures are taken from `results.tar.gz`.

## Expected differences

- **Self-hosted generations** are greedy (top-k = 1) and recorded with the identity of the model file;
  on other hardware or another llama.cpp build some diagrams differ (a floating-point difference changes one
  token and the rest of the output follows), so the estimates move within their confidence intervals.
- **API models** are not deterministic and may change or be retired by their providers.
- **Generation times** depend on the hardware.
