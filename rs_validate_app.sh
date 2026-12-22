#!/usr/bin/env bash
# Operator entry point. Keep logs and per-run scratch space outside the checkout.
set -eo pipefail
umask 077

usage() {
    cat <<'HELP'
Usage: ./rs_validate_app.sh [--full|--quick|--backend|--frontend|--helm|--help]

  --full      Default. Socket preflight, backend, frontend, simulated full-stack
              acceptance, Helm, shell and Git checks.
  --quick     pip check, Ruff lint and format check, ESLint, TypeScript, shell
              and Git checks. No builds, tests or chart downloads.
  --backend   pip check, Ruff lint and format check, and pytest.
  --frontend  ESLint, production build (includes TypeScript) and Playwright.
  --helm      Strict lint, render and check chart profiles and Kubernetes schemas
              with the repository's pinned tools. Requires network access.
  --help      Show this help and exit.

Syntax covers tracked and non-ignored untracked .sh files. ShellCheck checks
the launchers and validator if installed. Git checks cover staged and unstaged
whitespace. Logs default to
$HOME/logs/roguespyder-ops. Set RS_VALIDATION_LOG_DIR to change the directory.
HELP
}

if (( $# > 1 )); then
    usage >&2
    exit 2
fi
mode=--full
if (( $# )); then mode=$1; fi
case "$mode" in
    --help) usage; exit 0 ;;
    --full|--quick|--backend|--frontend|--helm) ;;
    *) usage >&2; exit 2 ;;
esac

# Resolve relative log overrides from the caller's directory before changing
# to the checkout. Resolve existing symlinks before checking containment.
unset CDPATH
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
log_dir=$(realpath -m -- "${RS_VALIDATION_LOG_DIR:-$HOME/logs/roguespyder-ops}")
if [[ "$log_dir" == "$root" || "$log_dir" == "$root/"* ]]; then
    echo "Choose a validation log directory outside the repository." >&2
    exit 2
fi
cd -- "$root"
mkdir -p -- "$log_dir"
log=$(mktemp -- "$log_dir/validation-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.log")

# Tests create private bundles and reject paths inside Git. Only clean up
# the directory we made, even when the caller already exported TMPDIR.
work=$(mktemp -d -- "$log_dir/.work-XXXXXXXX")
readonly work
export TMPDIR="$work"
# shellcheck disable=SC2317 # Called by the EXIT trap.
cleanup() {
    if [[ -d "$work" && ! -L "$work" ]]; then
        find "$work" -xdev -depth -delete
    fi
}
trap cleanup EXIT

# Keep application credentials out of the logger's environment too.
unset "${!OPS_@}" OPENAI_API_KEY
export PYTHONUNBUFFERED=1 CI=true

# Give the pipeline its own process group so Ctrl+C also stops npm's children.
# Leave tee running until the last line of the summary has reached disk.
validated_sha=$(git rev-parse HEAD)
receipt="$log_dir/validation-${validated_sha}-$(date -u +%Y%m%dT%H%M%SZ).json"
exec 3>&1 4>&2
exec > >(trap '' INT TERM HUP; exec tee -- "$log") 2>&1
logger_pid=$!
printf 'Validation log: %s\n' "$log"
printf 'Validated commit: %s\n' "$validated_sha"
interrupted=0
# shellcheck disable=SC2317 # Called by the signal traps.
stop_pipeline() {
    interrupted=$1
    trap '' INT TERM HUP
    kill -s "$2" -- "-$pipeline_pid" 2>/dev/null || true
}

set -m
bash scripts/validation/validate.sh "$mode" </dev/null &
pipeline_pid=$!
set +m
trap 'stop_pipeline 130 INT' INT
trap 'stop_pipeline 143 TERM' TERM
trap 'stop_pipeline 129 HUP' HUP
status=0
wait "$pipeline_pid" || status=$?
if (( interrupted )); then
    # A trapped signal breaks wait before the pipeline finishes its EXIT
    # summary. Reap it before releasing the log pipe or removing scratch files.
    wait "$pipeline_pid" 2>/dev/null || true
    status=$interrupted
fi
exec 1>&3 2>&4 3>&- 4>&-
if ! wait "$logger_pid"; then
    echo "Could not write the complete validation log." >&2
    if (( status == 0 )); then status=1; fi
fi
if (( status == 0 && interrupted == 0 )); then
    tmp_receipt=$(mktemp -- "$log_dir/.receipt-XXXXXX")
    printf '{"schema":1,"status":"passed","commit":"%s","mode":"%s","finished_utc":"%s","log":"%s"}\n' \
        "$validated_sha" "$mode" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(basename -- "$log")" >"$tmp_receipt"
    chmod 600 "$tmp_receipt"
    mv -- "$tmp_receipt" "$receipt"
    printf 'Validation receipt: %s\n' "$receipt"
fi
exit "$status"
