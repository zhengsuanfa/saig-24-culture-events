#!/usr/bin/env bash
# Build the public static demo (no backend, no keys): export a snapshot from a real local run, build the
# frontend with VITE_STATIC_DEMO=1, add the snapshot and Netlify SPA fallback/headers, then scan.
# Output: frontend/.dist-static (git-ignored). Deploy only by uploading that folder (see README).
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/node/bin:$PATH"
node scripts/static-demo/export.mjs
(cd frontend && rm -rf .dist-static && VITE_STATIC_DEMO=1 npx vite build --outDir .dist-static --emptyOutDir >/dev/null)
cp -R .data/static-demo/demo frontend/.dist-static/demo
printf '/*  /index.html  200\n' > frontend/.dist-static/_redirects
cat > frontend/.dist-static/_headers <<'H'
/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  X-Frame-Options: DENY
H
bash scripts/static-demo/scan.sh frontend/.dist-static
