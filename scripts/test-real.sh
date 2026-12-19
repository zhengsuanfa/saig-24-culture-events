#!/usr/bin/env bash
# Real external services supplementary test against the running dev stack (scripts/start.sh).
cd "$(dirname "$0")/.."
backend/.venv/bin/python scripts/real_services.py --base "${1:-http://127.0.0.1:8124}"
