#!/usr/bin/env bash
# Run a command in the replication container, as your user, with models/work/cache mounted.
#
#   docker/run.sh [cpu|gpu] [COMMAND...]
#
# Default command: the installation check. Examples:
#   docker/run.sh cpu replication-package/scripts/reproduce_analysis.sh
#   docker/run.sh gpu replication-package/scripts/download_models.sh subset
#   docker/run.sh gpu replication-package/scripts/run_subset.sh
#   docker/run.sh gpu bash                      # interactive shell
# The image is built on first use (docker compose build); BUILD=1 forces a rebuild.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
variant="${1:-cpu}"; shift || true
[[ "$variant" == cpu || "$variant" == gpu ]] || { echo "usage: $0 [cpu|gpu] [COMMAND...]" >&2; exit 2; }
export HOST_UID="$(id -u)" HOST_GID="$(id -g)"
export COMPOGEN_MODELS_DIR="${COMPOGEN_MODELS_DIR:-$(cd .. && pwd)/replication-package/models}"
export COMPOGEN_WORK_DIR="${COMPOGEN_WORK_DIR:-$(cd .. && pwd)/replication-package/work}"
export COMPOGEN_HF_CACHE="${COMPOGEN_HF_CACHE:-$(cd .. && pwd)/replication-package/hf-cache}"
mkdir -p "$COMPOGEN_MODELS_DIR" "$COMPOGEN_WORK_DIR" "$COMPOGEN_HF_CACHE"
image="compogen-replication:$([[ $variant == gpu ]] && echo cuda || echo cpu)"
if [[ "${BUILD:-0}" == 1 ]] || ! docker image inspect "$image" >/dev/null 2>&1; then
  docker compose -f compose.yaml build ${DOCKER_BUILD_ARGS:-} "$variant"
fi
tty=(); [[ -t 0 && -t 1 ]] || tty=(-T)
exec docker compose -f compose.yaml run --rm "${tty[@]}" "$variant" "$@"
