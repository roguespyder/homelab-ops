#!/usr/bin/env bash

set -eo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "===== ROGUESPYDER OPS HOST PREINSTALL ====="

if [[ "$(uname -s)" != "Linux" ]]; then
    echo "Automated host setup currently supports Linux."
    exit 1
fi

source /etc/os-release

case "$ID" in
    ubuntu|debian)
        ;;
    *)
        echo "Automated package installation is not supported on $ID."
        exit 1
        ;;
esac

echo "===== INSTALL SYSTEM DEPENDENCIES ====="

sudo apt-get update

sudo apt-get install -y \
    git \
    curl \
    ca-certificates \
    build-essential \
    python3 \
    python3-venv \
    python3-pip \
    make

echo "===== VERIFY PYTHON ====="

"${OPS_PYTHON:-python3.14}" - <<'PY'
import sys

if sys.version_info[:2] != (3, 14):
    raise SystemExit("Python 3.14 is required.")

print(sys.version)
PY

echo "===== INSTALL NVM ====="

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"

if [[ ! -s "$NVM_DIR/nvm.sh" ]]; then
    git clone \
        --branch v0.41.0 \
        --depth 1 \
        https://github.com/nvm-sh/nvm.git \
        "$NVM_DIR"
fi

source "$NVM_DIR/nvm.sh"

cd "$ROOT_DIR"

echo "===== CHECK NPM CONFIGURATION ====="

if [[ -f "$HOME/.npmrc" ]] && \
    grep -qE '^[[:space:]]*(prefix|globalconfig)[[:space:]]*=' \
        "$HOME/.npmrc"; then

    echo "Existing npm configuration conflicts with NVM."
    echo "Review ~/.npmrc before continuing."
    exit 1
fi

echo "===== INSTALL PROJECT NODE VERSION ====="

nvm install
nvm use

echo "===== VERIFY DEVELOPMENT RUNTIMES ====="

"${OPS_PYTHON:-python3.14}" --version
node --version
npm --version
git --version
make --version

echo "===== HOST PREINSTALL COMPLETE ====="
