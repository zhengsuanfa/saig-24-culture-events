#!/usr/bin/env bash
# Remove ALL judge demo/sandbox spaces of a profile (organisation data untouched).
# Usage: scripts/reset-demo.sh [dev|test]   ·  scripts/reset-demo.sh test --wipe  (delete the whole isolated test data dir)
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh "${1:-dev}"
if [ "${2:-}" = "--wipe" ]; then
  [ "$PROFILE" = "test" ] || { echo "--wipe only allowed for the test profile"; exit 1; }
  rm -rf "$ROOT/.data/test"; echo "removed $ROOT/.data/test"; exit 0
fi
(cd backend && "$PY" -m app.admin reset-demos)
