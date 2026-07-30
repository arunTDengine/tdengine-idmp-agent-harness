#!/usr/bin/env bash
# Portable TDengine IDMP agent harness — works against any IDMP instance.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

cmd="${1:-}"
shift || true

usage() {
  cat <<EOF
TDengine IDMP Agent Harness (any instance)

Usage:
  $0 init                          # create .env from example if missing
  $0 doctor                        # verify URL + credentials + API reachability
  $0 tick [--batch-size N] [--allow-write]
  $0 daemon [--interval SECONDS] [--batch-size N]
  $0 coverage
  $0 catalog
  $0 status
  $0 reset                         # clear local state/logs for a new instance

Required env (in .env or shell):
  IDMP_URL                 e.g. https://idmp.example.com:6042
  and one of:
    IDMP_API_KEY
    IDMP_USER + IDMP_PASSWORD
    IDMP_TOKEN_FILE
    Cursor MCP config (IDMP_MCP_CONFIG / IDMP_MCP_SERVER)

Optional:
  BATCH_SIZE=6
  INTERVAL_SECONDS=120
  ALLOW_WRITE=0
  IDMP_REQUEST_TIMEOUT=30
EOF
}

case "$cmd" in
  ""|-h|--help|help)
    usage
    exit 0
    ;;
  init)
    if [[ ! -f .env ]]; then
      cp .env.example .env
      echo "Created .env — edit IDMP_URL and credentials, then run: $0 doctor"
    else
      echo ".env already exists"
    fi
    mkdir -p data logs
    ;;
  tick|daemon|coverage|catalog|doctor|reset)
    exec python3 -m harness.loop "$cmd" "$@"
    ;;
  status)
    python3 -m harness.loop coverage
    if [[ -f data/last_tick.json ]]; then
      echo "--- last tick ---"
      cat data/last_tick.json
    fi
    ;;
  *)
    usage
    exit 1
    ;;
esac
