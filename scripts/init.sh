#!/usr/bin/env bash
# One-time setup: Python venv + deps, OFL fonts, frontend deps, .env, migrations, seed.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh dev
echo "== Python venv (backend/.venv, Python $(python3 --version 2>&1))"
[ -x backend/.venv/bin/python ] || python3 -m venv backend/.venv
backend/.venv/bin/pip install -q --upgrade pip
backend/.venv/bin/pip install -q -r backend/requirements.lock.txt
echo "== Fonts (Noto Serif/Sans SC, SIL OFL 1.1, sha256-pinned)"
backend/.venv/bin/python scripts/fetch_fonts.py
echo "== Frontend deps (npm ci)"
(cd frontend && npm ci --no-audit --no-fund)
if [ ! -f .env ]; then
  pw=$(backend/.venv/bin/python -c "import secrets;print(secrets.token_urlsafe(12))")
  sed "s/^ORGANIZER_PASSWORD=.*/ORGANIZER_PASSWORD=$pw/" .env.example > .env
  echo "== Created .env (organiser login: linqing / password stored in .env, not printed)"
fi
echo "== Migrate + seed dev database ($DATA_DIR)"
(cd backend && .venv/bin/alembic upgrade head && .venv/bin/python -m app.seed)
if [ -d "/Applications/Google Chrome.app" ]; then
  echo "== Browser tests will use the installed Google Chrome (channel=chrome)"
else
  echo "== Google Chrome not found: run 'cd frontend && npx playwright install chromium' before scripts/test-all.sh"
fi
echo "Done. Start with: scripts/start.sh"
