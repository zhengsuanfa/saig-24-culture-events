#!/usr/bin/env bash
# Real external services (补测) against the RUNNING dev stack (scripts/start.sh → 5124/8124).
# Costs model tokens: SAIG ping + 2 plan generations + 2 copy generations on two new Jiang'an themes
# (≈ 10–30k tokens in total; the exact count of this run is printed and saved to evidence/saig-real/).
# Not part of scripts/test-all.sh. External SMTP inbox / SMS sandbox stay BLOCKED until authorised.
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/node/bin:$PATH"
API="${1:-http://127.0.0.1:8124}"
WEB="${2:-http://127.0.0.1:5124}"
echo "== 1/2 服务端黑盒：SAIG 连通 + 新主题策划案 + 新主题文案（另含外部信箱 / 短信沙箱状态）"
backend/.venv/bin/python scripts/real_services.py --base "$API"
RC1=$?
echo "== 2/2 浏览器真实链路：浏览器 → 本应用后端 → SAIG（新主题：生成 → 编辑 → 存版本 → 发布 → 海报 → 扫码报名）"
(cd frontend && E2E_BASE="$WEB" E2E_API="$API" npx playwright test -c playwright.real.config.ts)
RC2=$?
backend/.venv/bin/python - "$API" <<'PY'
import json, sys, httpx
u = httpx.get(sys.argv[1] + "/api/v1/llm/status", timeout=30).json().get("usage_24h") or {}
print(f"SAIG 近 24 小时累计（含本次）：{u.get('calls')} 次调用，prompt {u.get('prompt_tokens')} + completion {u.get('completion_tokens')} tokens")
PY
echo "exit codes: api=$RC1 browser=$RC2"
[ $RC1 -eq 0 ] && [ $RC2 -eq 0 ]
