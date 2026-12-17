#!/usr/bin/env bash
# Download and verify the models: download_models.sh subset | judges | all | embeddings | <name>...
# GGUF files go to $COMPOGEN_MODELS_DIR (default replication-package/models). See download_models.py.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
exec "$PYTHON" "$SCRIPTS_DIR/download_models.py" "$@"
