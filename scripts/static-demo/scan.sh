#!/usr/bin/env bash
# Scan a built static folder before upload. Prints counts only, never values. Fails on any hit.
set -uo pipefail
cd "$(dirname "$0")/../.."
DIR=${1:-frontend/.dist-static}
hits=0; checked=0
for envf in .env backend/.env frontend/.env; do
  [ -f "$envf" ] || continue
  while IFS= read -r line; do
    case "$line" in ''|'#'*) continue;; esac
    v=${line#*=}; v=${v%\"}; v=${v#\"}; v=${v%\'}; v=${v#\'}
    [ ${#v} -lt 6 ] && continue
    case "$v" in http://127.0.0.1*|http://localhost*|true|false|local-sink|real|dev|test|video) continue;; esac
    checked=$((checked+1))
    grep -rqF -- "$v" "$DIR" && hits=$((hits+1))
  done < "$envf"
done
echo "env values checked=$checked hits=$hits"
loc=$(grep -rlE "127\.0\.0\.1|localhost:[0-9]" "$DIR" | wc -l | tr -d ' '); echo "files with 127.0.0.1/localhost: $loc"
gw=$(grep -rl "markyin" "$DIR" | wc -l | tr -d ' '); echo "files with model gateway host: $gw"
mail=$(grep -rhoE "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}" "$DIR" --include=*.json | grep -viE "\.invalid$|\.local$|@example\.(com|org)$" | sort -u | wc -l | tr -d ' '); echo "non-test emails in snapshot: $mail"
phone=$(grep -rhoE "(^|[^0-9])1[3-9][0-9]{9}([^0-9]|$)" "$DIR" --include=*.json | wc -l | tr -d ' '); echo "phone-like numbers in snapshot: $phone"
[ "$hits" -eq 0 ] && [ "$loc" -eq 0 ] && [ "$gw" -eq 0 ] && [ "$mail" -eq 0 ] && [ "$phone" -eq 0 ] && echo "SCAN OK" || { echo "SCAN FAILED"; exit 1; }
