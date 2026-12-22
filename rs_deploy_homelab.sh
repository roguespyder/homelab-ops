#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == --help ]]; then exec bash "$ROOT/scripts/deploy/homelab.sh" --help; fi
config=${RS_OPS_CONFIG:-$HOME/.config/roguespyder/ops.env}
if [[ -r "$config" ]]; then
    if [[ $(stat -c '%a' "$config") != 600 ]]; then
        echo "Operator configuration must have mode 600: $config" >&2
        exit 2
    fi
    # shellcheck disable=SC1090
    set -a
    source "$config"
    set +a
fi
state_root=${RS_STATE_ROOT:-$HOME/.local/state/roguespyder}
mkdir -p -m 700 "$state_root/deployment-logs" "$state_root/locks"
exec 9>"$state_root/locks/deployment.lock"
flock -n 9 || { echo 'Another deployment operation holds the lock.' >&2; exit 75; }
log="$state_root/deployment-logs/deploy-$(date -u +%Y%m%dT%H%M%SZ).log"
exec > >(tee -a "$log") 2>&1
bash "$ROOT/scripts/deploy/homelab.sh" "$@"
