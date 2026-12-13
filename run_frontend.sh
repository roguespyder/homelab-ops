#!/usr/bin/env bash

set -eo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TOKEN_FILE="$HOME/.local/state/roguespyder-demo/token"

export NVM_DIR="$HOME/.nvm"

if [[ ! -s "$NVM_DIR/nvm.sh" ]]; then
    echo "ERROR: NVM installation not found."
    exit 1
fi

# shellcheck source=/dev/null
source "$NVM_DIR/nvm.sh"

cd "$ROOT"
nvm use

if [[ ! -s "$TOKEN_FILE" ]]; then
    echo "ERROR: Existing API token not found: $TOKEN_FILE"
    exit 1
fi

unset OPS_API_TOKEN
export OPS_LOCAL_PROXY=1
export API_PORT=8000
export UI_PORT=5173

printf '\n===== VERIFY BACKEND CONNECTIVITY =====\n'

if ! curl --noproxy '*' -fsS \
    --connect-timeout 3 \
    --max-time 5 \
    http://127.0.0.1:8000/api/v1/health; then
    printf '\nERROR: Start run_backend.sh first.\n'
    exit 1
fi

printf '\n\n===== BUILD FRONTEND =====\n'

cd "$ROOT/frontend"
npm run build

printf '\n===== ROGUESPYDER OPS FRONTEND =====\n'
printf 'Checkpoint: %s\n' "$(git rev-parse --short HEAD)"
printf 'Node:       %s\n' "$(node --version)"
printf 'Dashboard:  http://127.0.0.1:5173\n\n'

OPS_API_TOKEN="$(cat "$TOKEN_FILE")"
export OPS_API_TOKEN
exec npm run serve
