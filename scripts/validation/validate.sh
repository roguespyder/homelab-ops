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

while IFS= read -r -d '' script; do
    echo "Checking: $script"
    bash -n "$script"
done < <(find scripts -type f -name '*.sh' -print0)

echo "===== VALIDATE PYTHON DEPENDENCIES ====="

backend/.venv/bin/python -m pip check

echo "===== RUN APPLICATION TESTS ====="

make test

echo "===== RUN LINTERS ====="

make lint

echo "===== BUILD FRONTEND ====="

make build

echo "===== VALIDATION COMPLETE ====="
