#!/bin/bash
# Calibration data collection script.
# Run from the repo root: bash script/run_calibration.sh
#
# Prerequisites:
#   - pip install -e .
#   - .env with API keys (OPENAI_API_KEY, GEMINI_API_KEY, MISTRAL_API_KEY)
#   - GPU server with Llama.cpp models in ./models/
#
# What this script runs (in order):
#   1. Identity experiments — generates IDENTITY experiments for all items/diagrams,
#      including lissa/teammates details_00 (seed=1).
#   2. CodeBLEU calibration — pairwise CodeBLEU matrices for all datasets.
#   3. Embedding calibration — intrinsic + extrinsic matrices for all datasets
#      (Qwen3-Embedding-4B and 8B). Covers lissa details_00 after step 1.
#   4. LLM calibration — binary yes/no judge for all model families:
#        4a. Local LLAMACPP models (gemma-3-27b, Qwen3-32B)
#        4b. Gemini (gemini-3-flash-preview)
#        4c. OpenAI (gpt-5.2)
#        4d. Mistral Large (mistral-large-2512)
#   5. Graph similarity calibration (two stages):
#        5a. Mask computation — NxN embedding masks stored per spec (parallelized threads)
#        5b. Similarity computation — loads stored masks, runs graph matching (parallelized processes)

set -euo pipefail

log() { echo "[$(date '+%H:%M:%S')] $*"; }

# ---------------------------------------------------------------------------
# Step 1: Identity experiments
# ---------------------------------------------------------------------------
log "=== Step 1: Identity experiments ==="
python -c "
from uml_generator.presets.generation.identity import run_identity_experiments
run_identity_experiments()
"

# ---------------------------------------------------------------------------
# Step 2: CodeBLEU calibration
# ---------------------------------------------------------------------------
log "=== Step 2: CodeBLEU calibration ==="
python -m uml_generator.tools.run_codebleu_calibration

# ---------------------------------------------------------------------------
# Step 3: Embedding calibration (intrinsic + extrinsic, all datasets)
# ---------------------------------------------------------------------------
log "=== Step 3: Embedding calibration ==="
python -m uml_generator.tools.run_embedding_calibration

# ---------------------------------------------------------------------------
# Step 4a: LLM calibration — local LLAMACPP models
# ---------------------------------------------------------------------------
log "=== Step 4a: LLM calibration (LLAMACPP) ==="
python -m uml_generator.tools.run_llm_eval_calibration

# ---------------------------------------------------------------------------
# Step 4b: LLM calibration — Gemini
# ---------------------------------------------------------------------------
log "=== Step 4b: LLM calibration (Gemini) ==="
python -m uml_generator.tools.run_llm_eval_calibration_gemini

# ---------------------------------------------------------------------------
# Step 4c: LLM calibration — OpenAI
# ---------------------------------------------------------------------------
log "=== Step 4c: LLM calibration (OpenAI) ==="
python -m uml_generator.tools.run_llm_eval_calibration_openai

# ---------------------------------------------------------------------------
# Step 4d: LLM calibration — Mistral Large
# ---------------------------------------------------------------------------
log "=== Step 4d: LLM calibration (Mistral Large) ==="
python -m uml_generator.tools.run_llm_eval_calibration_mistral

# ---------------------------------------------------------------------------
# Step 5a: Graph similarity calibration — mask computation
# ---------------------------------------------------------------------------
log "=== Step 5a: Graph similarity calibration masks ==="
python -m uml_generator.tools.run_graph_similarity_calibration_mask

# ---------------------------------------------------------------------------
# Step 5b: Graph similarity calibration — similarity computation
# ---------------------------------------------------------------------------
log "=== Step 5b: Graph similarity calibration ==="
python -m uml_generator.tools.run_graph_similarity_calibration

log "=== All calibration runs completed ==="
