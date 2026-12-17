#!/bin/sh
# One-shot init job runner (compose services `init-db` and `init-search`).
#
# Usage: run-steps.sh <module> [<module> ...]
# Runs `python -m <module>` for each module in order. A module that doesn't exist yet in the installed
# uml_generator package is skipped with a notice, so the job succeeds (no-op) until the step that
# provides it (M2, M3, M5) is merged. A module that exists and fails makes the job fail.
#
# Every step must be idempotent: the jobs run on each `docker compose up`.
# Extra arguments for a step: INIT_ARGS_<module with dots replaced by underscores>, e.g.
#   INIT_ARGS_uml_generator_tools_build_search_index="--recreate"
set -eu

if [ "$#" -eq 0 ]; then
  echo "init: no steps given" >&2
  exit 64
fi

for module in "$@"; do
  if ! python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec(sys.argv[1]) else 1)" \
      "$module" 2>/dev/null; then
    echo "init: skip $module (not provided by this image yet)"
    continue
  fi
  var="INIT_ARGS_$(echo "$module" | tr '.' '_')"
  eval "extra=\${$var:-}"
  echo "init: run python -m $module $extra"
  # shellcheck disable=SC2086  # word splitting of the extra arguments is intended
  python -m "$module" $extra
done
echo "init: done"
