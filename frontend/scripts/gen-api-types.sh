#!/usr/bin/env bash
# Regenerates src/lib/api/types.ts from the gateway OpenAPI document.
#
#   scripts/gen-api-types.sh [path-or-url]
#
# Default source: ../dev/contracts/api.openapi.json (exported by the backend, see PLAN M0).
# A running gateway works too: scripts/gen-api-types.sh http://localhost:8000/openapi.json
# openapi-typescript runs through npx (pinned) because it does not accept TypeScript 6 as a peer.
set -euo pipefail
cd "$(dirname "$0")/.."
SOURCE="${1:-../dev/contracts/api.openapi.json}"
npx --yes openapi-typescript@7.13.0 "$SOURCE" -o src/lib/api/types.ts
