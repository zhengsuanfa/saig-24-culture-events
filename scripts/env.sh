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
  # the default test run never calls the paid model gateway (real calls: scripts/test-real.sh on dev)
  export SAIG_BASE_URL= SAIG_API_KEY= SAIG_MODEL=
elif [ "$PROFILE" = "snapshot" ]; then
  # Static-demo snapshot export (scripts/static-demo/export.mjs): own ports and data dir, .env is NOT read
  # (no model, no keys), public URLs point at the static Netlify copy so poster QR codes open its demo pages.
  export APP_ENV=snapshot API_PORT=9154 FRONTEND_PORT=6154 SINK_SMTP_PORT=7250 SINK_HTTP_PORT=7251 SAIG24_SKIP_DOTENV=1
  export SMTP_PORT=7250 MAILBOX_API=http://127.0.0.1:7251 PUBLIC_BASE_URL=${STATIC_DEMO_ORIGIN:-https://saig-24-culture-events.netlify.app}
  export DATA_DIR="$ROOT/.data/snapshot" BACKEND_URL=http://127.0.0.1:9154 SMTP_MODE=local-sink SMTP_HOST=127.0.0.1
  export WORKER_POLL_SECONDS=0.3 DEMO_RATE_PER_HOUR=1000 DEMO_RATE_PER_IP_HOUR=1000 REGISTER_RATE_PER_MIN=1000
  # throwaway organizer for the seed step only (snapshot DB is temporary; the export uses a demo space token)
  export ORGANIZER_USERNAME=snapshot ORGANIZER_PASSWORD=${ORGANIZER_PASSWORD_SNAPSHOT:-$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')}
elif [ "$PROFILE" = "video" ]; then
  # Judge-video recording (scripts/video/q24.mjs): own ports and data dir, real model from .env, production build.
  export APP_ENV=video API_PORT=9144 FRONTEND_PORT=6144 SINK_SMTP_PORT=7248 SINK_HTTP_PORT=7249
  export SMTP_PORT=7248 MAILBOX_API=http://127.0.0.1:7249 PUBLIC_BASE_URL=http://127.0.0.1:6144
  export DATA_DIR="$ROOT/.data/video" BACKEND_URL=http://127.0.0.1:9144 SMTP_MODE=local-sink SMTP_HOST=127.0.0.1
  export WORKER_POLL_SECONDS=0.3 DEMO_RATE_PER_HOUR=1000 DEMO_RATE_PER_IP_HOUR=1000 REGISTER_RATE_PER_MIN=1000
else
  export APP_ENV=dev API_PORT=8124 FRONTEND_PORT=5124 SINK_SMTP_PORT=7240 SINK_HTTP_PORT=7241
  export DATA_DIR="$ROOT/.data/dev" BACKEND_URL=http://127.0.0.1:8124
fi
RUN="$ROOT/.run/$PROFILE"
mkdir -p "$RUN"
# Model gateway key fallback (dev only): if neither the environment nor .env has SAIG_API_KEY, try the
# login keychain item silently; failure simply leaves the gateway "未配置". Never echoed or logged.
if [ "$PROFILE" != "test" ] && [ -z "${SAIG_API_KEY:-}" ] && ! grep -qs '^SAIG_API_KEY=..*' "$ROOT/.env"; then
  { _saig_x=$-; set +x; } 2>/dev/null
  # keychain item names come from the environment or the git-ignored .env (only these two names are read from it);
  # no account name lives in the repo; unset → this step is skipped
  for _kv in SAIG_KEYCHAIN_SERVICE SAIG_KEYCHAIN_ACCOUNT; do
    if [ -z "$(eval echo "\${$_kv:-}")" ] && [ -f "$ROOT/.env" ]; then
      _v="$(sed -n "s/^$_kv=//p" "$ROOT/.env" | tail -n 1 | sed -e 's/^["'"'"']//' -e 's/["'"'"']$//')"
      [ -n "$_v" ] && export "$_kv=$_v"
    fi
  done
  unset _kv _v
  _saig_k=""
  if [ -n "${SAIG_KEYCHAIN_SERVICE:-}" ]; then
    _saig_k="$(security find-generic-password -s "$SAIG_KEYCHAIN_SERVICE" ${SAIG_KEYCHAIN_ACCOUNT:+-a "$SAIG_KEYCHAIN_ACCOUNT"} -w 2>/dev/null || true)"
  fi
  if [ -n "$_saig_k" ]; then export SAIG_API_KEY="$_saig_k"; fi
  unset _saig_k
  case $_saig_x in *x*) set -x ;; esac
  unset _saig_x
fi
