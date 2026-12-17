#!/usr/bin/env bash
# Level 2 (< 1 h on a GPU with >= 8 GB): re-run a slice of the study with small self-hosted models
# (default: Qwen3-4B and Gemma 3 4B IT; 3 specifications, seed 21, 0/2 few-shot examples, with and
# without grammar prompting and grammar-constrained decoding = 48 diagrams), evaluate it (syntax,
# CodeBLEU, embedding similarity, self-judging LLM), export it to the results layout and compare
# it with the shipped results of the same configurations (WORKDIR/comparison.md).
#
# Needs the subset models:  replication-package/scripts/download_models.sh subset
# Options are passed to pipeline.py, e.g.
#   run_subset.sh --local-models Qwen3-4B-Q4_K_M          # no Hugging Face token needed
#   run_subset.sh --items se2_exams/20200904 --few-shots 0 # smaller
#   run_subset.sh --remote-models mistral                  # adds Mistral Large (MISTRAL_API_KEY in .env)
#   run_subset.sh --stages compare                         # only redo the comparison
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
exec "$PYTHON" "$SCRIPTS_DIR/pipeline.py" --profile subset "$@"
