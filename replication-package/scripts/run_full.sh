#!/usr/bin/env bash
# Level 3 (days of GPU time + paid API calls): re-run the complete study and the paper analysis.
# 15,640 generations (10 self-hosted models x 17 specifications x 5 seeds x 16 prompt settings, and
# 3 API models x 8 settings), all evaluators and LLM judges, metric calibration, export, analysis.
#
# Needs: all models (download_models.sh all, ~140 GB), a GPU with >= 24 GB for the 27B/32B models,
# and OPENAI_API_KEY, GEMINI_API_KEY, MISTRAL_API_KEY in the repository-root .env.
# The run is resumable: re-run the same command after an interruption.
# Options are passed to pipeline.py, e.g.
#   run_full.sh --remote-models               # no API models (self-hosted part of the study only)
#   run_full.sh --stages export analysis      # only export and analyse an existing run
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
exec "$PYTHON" "$SCRIPTS_DIR/pipeline.py" --profile full "$@"
