#!/usr/bin/env bash
# Dependency vulnerability audit (read-only; changes nothing).
#   frontend: npm audit against frontend/package-lock.json
#   backend:  pip-audit against backend/requirements.lock.txt (pins only, no resolution)
# pip-audit is not a project dependency. Use one on PATH or set PIP_AUDIT=/path/to/pip-audit, e.g. from a throwaway venv:
#   python3 -m venv /tmp/audit-venv && /tmp/audit-venv/bin/pip install pip-audit   (PyPI, free, Apache-2.0)
# Both tools send package names and versions (no project data) to the npm registry and to PyPI/OSV.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/node/bin:$PATH"
echo "== npm audit (frontend)"
(cd "$ROOT/frontend" && npm audit); NPM=$?
echo "== pip-audit (backend/requirements.lock.txt)"
PA="${PIP_AUDIT:-$(command -v pip-audit || true)}"
if [ -z "$PA" ]; then
  echo "BLOCKED pip-audit not found: set PIP_AUDIT or install it in a throwaway venv (see header)"; PIP=2
else
  "$PA" -r "$ROOT/backend/requirements.lock.txt" --no-deps --disable-pip 2>&1 | grep -v "NotOpenSSLWarning\|warnings.warn"; PIP=${PIPESTATUS[0]}
fi
echo "exit codes: npm=$NPM pip=$PIP   (non-zero pip = known advisories; see README → 依赖安全审计)"
