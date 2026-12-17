#!/usr/bin/env bash
# Dev frontend against the REAL stack — no mock gateway, real PlantUML renderer.
#
# Expects the compose stack to be up (`docker compose up -d`: gateway published on
# 127.0.0.1:8000) and a host-published plantuml renderer (the `compogen-plantuml-lh`
# container on 127.0.0.1:8081; the compose `plantuml` service itself is not published,
# services reach it internally at http://plantuml:8080).
#
# Overrides: API_URL, PLANTUML_SERVER_URL, PORT; MOCK_API=1 goes back to the mock.
set -euo pipefail
cd "$(dirname "$0")/.."

export API_URL="${API_URL:-http://127.0.0.1:8000}"
export PLANTUML_SERVER_URL="${PLANTUML_SERVER_URL:-http://127.0.0.1:8081}"
export MOCK_API="${MOCK_API:-0}"

if ! curl -sf -o /dev/null --max-time 3 "$API_URL/health"; then
  echo "warning: no gateway at $API_URL — start the stack first (docker compose up -d)" >&2
fi
if ! curl -sf -o /dev/null --max-time 3 "$PLANTUML_SERVER_URL/"; then
  echo "warning: no plantuml renderer at $PLANTUML_SERVER_URL — the Image view will offer the Graph view only" >&2
fi

exec npm run dev -- --port "${PORT:-3000}"
