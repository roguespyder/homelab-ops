#!/usr/bin/env bash

set -eo pipefail
umask 077

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:-passive}"

STATE_ROOT="$HOME/.local/state"
DEMO_STATE="$STATE_ROOT/roguespyder-demo"
PASSIVE_STATE="$STATE_ROOT/roguespyder-passive"
TOKEN_FILE="$DEMO_STATE/token"

mkdir -p "$DEMO_STATE" "$PASSIVE_STATE"

if [[ ! -s "$TOKEN_FILE" ]]; then
    echo "ERROR: Existing API token not found: $TOKEN_FILE"
    exit 1
fi

OPS_API_TOKEN="$(cat "$TOKEN_FILE")"
export OPS_API_TOKEN
export OPS_SCHEDULING_ENABLED=false

unset OPS_DATABASE_PATH OPS_DEMO_DATABASE_PATH

case "$MODE" in
    passive)
        export OPS_DEMO_ENABLED=false
        export OPS_DATABASE_PATH="$PASSIVE_STATE/inventory.sqlite"
        export OPS_INTERFACES_ENABLED=true
        export OPS_LOCAL_HOST_ENABLED="${OPS_LOCAL_HOST_ENABLED:-true}"
        export OPS_ROUTES_ENABLED=true
        export OPS_NEIGHBORS_ENABLED=true
        DATABASE="$OPS_DATABASE_PATH"
        ;;
    demo)
        export OPS_DEMO_ENABLED=true
        export OPS_DEMO_DATABASE_PATH="$DEMO_STATE/demo.sqlite"
        export OPS_INTERFACES_ENABLED=false
        export OPS_ROUTES_ENABLED=false
        export OPS_NEIGHBORS_ENABLED=false
        DATABASE="$OPS_DEMO_DATABASE_PATH"
        ;;
    *)
        echo "Usage: $0 [passive|demo]"
        exit 1
        ;;
esac

cd "$ROOT/backend"

if [[ ! -x .venv/bin/python ]]; then
    echo "ERROR: Backend virtual environment not found."
    exit 1
fi

printf '\n===== ROGUESPYDER OPS BACKEND =====\n'
printf 'Mode:       %s\n' "$MODE"
printf 'Checkpoint: %s\n' "$(git rev-parse --short HEAD)"
printf 'Database:   %s\n' "$DATABASE"
printf 'API:        http://127.0.0.1:8000\n'
printf 'API docs:   http://127.0.0.1:8000/docs\n'
printf 'Scheduling: Disabled\n\n'

exec .venv/bin/python -m uvicorn app.main:app \
    --host 127.0.0.1 \
    --port 8000
