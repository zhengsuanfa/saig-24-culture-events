#!/usr/bin/env bash
# Full regression from a clean isolated test environment (ports 9124/6124/7242/7243,
# data in .data/test, pytest sink on 7244/7245). Never touches dev data.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
mkdir -p evidence/test-results
export PATH="$HOME/.local/node/bin:$PATH"
PY=backend/.venv/bin/python
echo "== 1/5 静态交接检查 (tests/verify.py)"
if python3 tests/verify.py; then echo "STATIC pass" > evidence/test-results/static.txt; else echo "STATIC fail" > evidence/test-results/static.txt; fi
echo "== 2/5 后端 pytest：单元 / 真实数据库集成 / API 契约 / 盲测"
(cd backend && .venv/bin/python -m pytest tests -q -p no:cacheprovider --junitxml="$ROOT/evidence/test-results/pytest.xml")
PYTEST_RC=$?
echo "== 3/5 启动隔离测试环境 (test profile)"
scripts/stop.sh test >/dev/null 2>&1
rm -rf .data/test
scripts/start.sh test || { echo "test stack failed to start"; exit 1; }
echo "== 4/5 评委用例 8 题（经真实 HTTP API，独立沙箱）"
$PY scripts/run_cases.py --base http://127.0.0.1:9124 --out evidence | tee evidence/test-results/judge-cases.txt
JUDGE_RC=${PIPESTATUS[0]}
echo "== 4b 实时栈时钟回归：27 个未到期演示空间积压 + 推进时钟 → 真实 worker 投递 → 本地信箱"
$PY scripts/live_clock_check.py --base http://127.0.0.1:9124 --backlog 27 | tee evidence/test-results/live-clock.txt
LIVE_RC=${PIPESTATUS[0]}
echo "== 5/5 浏览器端到端 (Playwright, Google Chrome)"
(cd frontend && E2E_BASE=http://127.0.0.1:6124 E2E_API=http://127.0.0.1:9124 npx playwright test 2>&1 | tee "$ROOT/evidence/test-results/e2e.txt"; exit ${PIPESTATUS[0]})
E2E_RC=$?
[ -f frontend/test-results/junit.xml ] && cp frontend/test-results/junit.xml evidence/test-results/e2e.xml
scripts/stop.sh test >/dev/null
$PY scripts/summarize.py
echo "exit codes: pytest=$PYTEST_RC judge=$JUDGE_RC live=$LIVE_RC e2e=$E2E_RC"
[ $PYTEST_RC -eq 0 ] && [ $JUDGE_RC -eq 0 ] && [ $LIVE_RC -eq 0 ] && [ $E2E_RC -eq 0 ]
