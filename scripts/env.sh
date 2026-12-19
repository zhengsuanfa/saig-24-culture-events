# shellcheck shell=bash
# Shared environment for dev / test profiles. Usage: source scripts/env.sh [dev|test]
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="${1:-${PROFILE:-dev}}"
export PATH="$HOME/.local/node/bin:$PATH"
PY="$ROOT/backend/.venv/bin/python"
if [ "$PROFILE" = "test" ]; then
  export APP_ENV=test API_PORT=9124 FRONTEND_PORT=6124 SINK_SMTP_PORT=7242 SINK_HTTP_PORT=7243
  export SMTP_PORT=7242 MAILBOX_API=http://127.0.0.1:7243 PUBLIC_BASE_URL=http://127.0.0.1:6124
  export DATA_DIR="$ROOT/.data/test" BACKEND_URL=http://127.0.0.1:9124 ORGANIZER_PASSWORD="${TEST_ORGANIZER_PASSWORD:-test-organizer-pass}"
  export SAIG24_SKIP_DOTENV=1 SMTP_MODE=local-sink SMTP_HOST=127.0.0.1 BACKOFF_BASE_SECONDS=1 WORKER_POLL_SECONDS=0.3
  export DEMO_RATE_PER_HOUR=1000 DEMO_RATE_PER_IP_HOUR=1000 REGISTER_RATE_PER_MIN=1000
else
  export APP_ENV=dev API_PORT=8124 FRONTEND_PORT=5124 SINK_SMTP_PORT=7240 SINK_HTTP_PORT=7241
  export DATA_DIR="$ROOT/.data/dev" BACKEND_URL=http://127.0.0.1:8124
fi
RUN="$ROOT/.run/$PROFILE"
mkdir -p "$RUN"
