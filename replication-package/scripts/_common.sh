# Shared settings of the replication scripts (sourced, not executed).
set -euo pipefail
SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="$(dirname "$SCRIPTS_DIR")"
REPO_DIR="$(dirname "$PACKAGE_DIR")"
BACKEND_DIR="$REPO_DIR/backend"
# Python with the backend installed: $PYTHON, else the repo-root .venv, else python3 on PATH
if [[ -z "${PYTHON:-}" ]]; then
  if [[ -x "$REPO_DIR/.venv/bin/python" ]]; then PYTHON="$REPO_DIR/.venv/bin/python"; else PYTHON="$(command -v python3)"; fi
fi
export COMPOGEN_MODELS_DIR="${COMPOGEN_MODELS_DIR:-$PACKAGE_DIR/models}"
export COMPOGEN_WORK_DIR="${COMPOGEN_WORK_DIR:-$PACKAGE_DIR/work}"
export MPLBACKEND=Agg
log() { printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
