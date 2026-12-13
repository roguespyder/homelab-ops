#!/usr/bin/env bash

set -eo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

cd "$ROOT_DIR"

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"

if [[ -s "$NVM_DIR/nvm.sh" ]]; then
    source "$NVM_DIR/nvm.sh"
    nvm use
fi

echo "===== VALIDATE SHELL SCRIPTS ====="
bash -n run_backend.sh
bash -n run_frontend.sh

while IFS= read -r -d '' script; do
    echo "Checking: $script"
    bash -n "$script"
done < <(find scripts -type f -name '*.sh' -print0)

echo "===== VALIDATE PYTHON DEPENDENCIES ====="

backend/.venv/bin/python -m pip check

echo "===== RUN APPLICATION TESTS ====="

(cd backend && timeout 60s .venv/bin/python -m pytest -v -o faulthandler_timeout=15)

echo "===== RUN LINTERS ====="

make lint
(cd backend && .venv/bin/python -m ruff format --check .)
(cd frontend && npm run typecheck)

echo "===== BUILD FRONTEND ====="

make build
(cd frontend && npm test && npm run acceptance)

echo "===== VALIDATION COMPLETE ====="
