#!/usr/bin/env bash
# Bootstrap calls this directly for application checks. The root launcher
# selects a scope and handles private scratch space, logging and interruption.
# Helpers run through stage or the EXIT trap, which ShellCheck 0.9 can't follow.
# shellcheck disable=SC2317
set -o pipefail
unset CDPATH
# chart.py uses assertions for security checks. An optimized Python shell
# would silently turn those off, and a local pytest filter can hide tests.
unset PYTHONOPTIMIZE PYTEST_ADDOPTS
# Bootstrap and scoped runs both use synthetic inputs. Override inference
# and scheduling from .env and clear inherited application credentials.
unset "${!OPS_@}" OPENAI_API_KEY
export OPS_INTELLIGENCE_ENABLED=false OPS_INTELLIGENCE_PROVIDER=disabled OPS_SCHEDULING_ENABLED=false
export KUBECONFIG=/dev/null
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." || exit 1
if (( $# > 1 )); then
    echo "Expected one validation scope" >&2
    exit 2
fi
mode=${1-application}
case "$mode" in
    application|--full|--quick|--backend|--frontend|--helm) ;;
    *) echo "Unknown validation scope" >&2; exit 2 ;;
esac

started=$SECONDS
active=
results=()
passed=0 failed=0 skipped=0 status=0
printf 'Validation %s started: %s\n' "$mode" "$(date -Is)"

summary() {
    if [[ -n "$active" ]]; then
        results+=("FAIL | $active (interrupted) | $((SECONDS - stage_start))s | exit=$1")
        failed=$((failed + 1))
    fi
    printf '\n===== Validation summary =====\n'
    printf '%s\n' "${results[@]}"
    printf 'PASS %d | FAIL %d | SKIP %d\n' "$passed" "$failed" "$skipped"
    printf 'Finished: %s | Elapsed: %ds | Exit: %d\n' "$(date -Is)" "$((SECONDS - started))" "$1"
}
trap 'summary "$?"' EXIT
trap 'echo "Validation interrupted"; exit 130' INT
trap 'echo "Validation interrupted"; exit 143' TERM
trap 'echo "Validation interrupted"; exit 129' HUP

# Keep running independent checks. Remember the first failure so a successful
# final check can't turn a broken build green.
stage() {
    local rc=0 result=PASS
    active=$1
    stage_start=$SECONDS
    shift
    printf '\n===== %s | %s =====\n' "$active" "$(date -Is)"
    "$@" || rc=$?
    if (( rc )); then
        result=FAIL
        failed=$((failed + 1))
        if (( status == 0 )); then status=$rc; fi
    else
        passed=$((passed + 1))
    fi
    local line="$result | $active | $((SECONDS - stage_start))s | exit=$rc"
    active=
    results+=("$line")
    printf '%s\n' "$line"
    return "$rc"
}

skip() {
    skipped=$((skipped + 1))
    results+=("SKIP | $1 | $2")
    printf 'SKIP | %s | %s\n' "$1" "$2"
}

if [[ "$mode" == --full ]]; then
    stage "Repository validation regressions" backend backend/.venv/bin/python -m unittest -v scripts.validation.test_validator || status=$?
    stage "Release security regressions" backend backend/.venv/bin/python -m unittest -v scripts.ci.test_release scripts.ci.test_ops_automation || status=$?
fi

shell_syntax() {
    # Include new entry points before staging. A syntax error anywhere in
    # the list must survive a successful parse of the last file.
    git ls-files -z --cached --others --exclude-standard -- '*.sh' |
        (
            rc=0
            while IFS= read -r -d '' file; do
                [[ -f "$file" ]] || continue
                bash -n -- "$file" || rc=$?
            done
            exit "$rc"
        )
}

whitespace() {
    # Git prints the offending source lines too. Keep only the diagnostics
    # so a local configuration change doesn't end up in a persistent log.
    git diff --no-color --no-ext-diff --check "$@" | sed '/^[+-]/d'
}

socket_preflight() {
    # Test asyncio's wakeup path and a local listener separately. A sandbox
    # may allow socket pairs but still prohibit starting the test servers.
    backend/.venv/bin/python - <<'PY'
import asyncio
import socket

left, right = socket.socketpair()
with left, right:
    left.sendall(b"test")
    assert right.recv(4) == b"test"


async def check():
    server = await asyncio.start_server(lambda r, w: w.close(), "localhost", 0)
    server.close()
    await server.wait_closed()


asyncio.run(check())
PY
}

backend() (
    cd backend || exit 1
    exec "$@"
)

frontend() (
    cd frontend || exit 1
    exec npm "$@"
)

prepare_node() {
    export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
    if [[ -s "$NVM_DIR/nvm.sh" ]]; then
        # shellcheck source=/dev/null
        source "$NVM_DIR/nvm.sh" --no-use || return
        nvm use || return
    fi
    node --version && npm --version
}

if [[ "$mode" == --full ]]; then
    stage "Asyncio and loopback sockets" socket_preflight
fi

case "$mode" in
    application|--full|--quick)
        stage "Bash syntax" shell_syntax
        if [[ "$mode" != application ]]; then
            if command -v shellcheck >/dev/null; then
                stage "ShellCheck" shellcheck rs_validate_app.sh run_backend.sh run_frontend.sh \
                    scripts/validation/validate.sh
            else
                skip "ShellCheck" "optional tool unavailable"
            fi
        fi
        ;;
esac

case "$mode" in
    application|--full|--quick|--backend)
        stage "Backend dependencies" backend .venv/bin/python -m pip check
        stage "Ruff lint" backend .venv/bin/python -m ruff check .
        stage "Ruff formatting" backend .venv/bin/python -m ruff format --check .
        if [[ "$mode" != --quick ]]; then
            stage "Backend tests" backend timeout --foreground 60s .venv/bin/python \
                -m pytest -v -o faulthandler_timeout=15
        fi
        ;;
esac

case "$mode" in
    application|--full|--quick|--frontend)
        if stage "Node and npm" prepare_node; then
            stage "ESLint" frontend run lint
            # The production build already runs tsc -b. Quick mode needs
            # the standalone check because it deliberately skips the build.
            if [[ "$mode" == --quick ]]; then
                stage "TypeScript" frontend run typecheck
            elif stage "TypeScript and production build" frontend run build; then
                stage "Playwright" frontend test
                if [[ "$mode" != --frontend ]]; then
                    stage "Simulated full-stack acceptance" frontend run acceptance
                fi
            else
                # A stale dist/ can make browser tests pass against yesterday's code.
                skip "Playwright" "build failed"
                if [[ "$mode" != --frontend ]]; then
                    skip "Simulated full-stack acceptance" "build failed"
                fi
            fi
        else
            skip "Frontend checks" "required Node or npm setup failed"
        fi
        ;;
esac

if [[ "$mode" == --full || "$mode" == --helm ]]; then
    # chart.py verifies its own pinned Helm and kubeconform downloads.
    stage "Helm and Kubernetes schemas" backend/.venv/bin/python scripts/ci/chart.py
fi
if [[ "$mode" == --full || "$mode" == --quick ]]; then
    stage "Unstaged whitespace" whitespace
    stage "Staged whitespace" whitespace --cached
fi
exit "$status"
