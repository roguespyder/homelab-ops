#!/usr/bin/env bash

set -eo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

cd "$ROOT_DIR"

echo "===== ROGUESPYDER OPS DEVELOPMENT BOOTSTRAP ====="

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"

if [[ -s "$NVM_DIR/nvm.sh" ]]; then
    source "$NVM_DIR/nvm.sh"
    nvm use
fi

echo "===== VERIFY REQUIRED RUNTIMES ====="

"${OPS_PYTHON:-python3.14}" - <<'PY'
import sys

if sys.version_info[:2] != (3, 14):
    raise SystemExit("Python 3.14 is required.")
PY

if ! command -v node >/dev/null 2>&1; then
    echo "Node.js is not installed."
    echo "Run scripts/setup/preinstall.sh first."
    exit 1
fi

EXPECTED_NODE="v$(cat .nvmrc)"

if [[ "$(node --version)" != "$EXPECTED_NODE" ]]; then
    echo "Expected Node.js $EXPECTED_NODE"
    echo "Detected Node.js $(node --version)"
    exit 1
fi

echo "===== CREATE PYTHON VIRTUAL ENVIRONMENT ====="

if [[ ! -x backend/.venv/bin/python ]]; then
    "${OPS_PYTHON:-python3.14}" -m venv backend/.venv
fi

echo "===== VERIFY VIRTUAL ENVIRONMENT ====="

backend/.venv/bin/python - <<'PY'
import sys

if sys.version_info[:2] != (3, 14):
    raise SystemExit("The virtual environment must use Python 3.14.")

print(sys.version)
PY

echo "===== INSTALL LOCKED PYTHON DEPENDENCIES ====="

backend/.venv/bin/python -m pip install \
    -r backend/requirements-dev.lock

backend/.venv/bin/python -m pip check

echo "===== INSTALL LOCKED FRONTEND DEPENDENCIES ====="

(
    cd frontend
    npm ci
    npx playwright install chromium --only-shell
)

echo "===== VALIDATE APPLICATION ====="

./scripts/validation/validate.sh

echo "===== DEVELOPMENT BOOTSTRAP COMPLETE ====="
