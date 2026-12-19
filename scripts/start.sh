#!/usr/bin/env bash
# Start mail sink, API, worker and frontend for a profile (dev default, or test).
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh "${1:-dev}"
start() { # name cmd...
  local name=$1; shift
  if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then echo "  $name already running"; return; fi
  nohup "$@" >"$RUN/$name.log" 2>&1 &
  echo $! >"$RUN/$name.pid"
  echo "  $name pid $(cat "$RUN/$name.pid") → $RUN/$name.log"
}
wait_http() { for _ in $(seq 1 60); do curl -sf "$1" >/dev/null 2>&1 && return 0; sleep 0.5; done; echo "timeout waiting for $1"; return 1; }
echo "== profile $PROFILE (api $API_PORT, web $FRONTEND_PORT, smtp $SINK_SMTP_PORT, mailbox $SINK_HTTP_PORT)"
(cd backend && .venv/bin/alembic upgrade head >/dev/null 2>&1 && .venv/bin/python -m app.seed >/dev/null)
cd backend
start mailsink "$PY" -m app.mailsink
start api .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" --workers 1
start worker "$PY" -m app.worker
cd ../frontend
if [ "$PROFILE" = "test" ] || [ "$PROFILE" = "video" ] || [ "$PROFILE" = "snapshot" ]; then
  # Test / video profiles serve a production build (no HMR, same bundle a judge would get).
  npx vite build --outDir ".dist-$PROFILE" --emptyOutDir --logLevel warn
  start web npx vite preview --outDir ".dist-$PROFILE" --port "$FRONTEND_PORT" --strictPort
else
  start web npx vite --port "$FRONTEND_PORT" --strictPort
fi
cd ..
wait_http "http://127.0.0.1:$API_PORT/api/v1/health"
wait_http "http://127.0.0.1:$SINK_HTTP_PORT/api/health"
wait_http "http://127.0.0.1:$FRONTEND_PORT/"
echo "运营端   http://127.0.0.1:$FRONTEND_PORT/"
echo "评委页   http://127.0.0.1:$FRONTEND_PORT/judge"
echo "API      http://127.0.0.1:$API_PORT/api/v1/health · /api/v1/ready · docs http://127.0.0.1:$API_PORT/api/docs"
echo "本地信箱 http://127.0.0.1:$SINK_HTTP_PORT/"
