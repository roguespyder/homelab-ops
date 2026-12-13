# Development Environment

## Supported development platform

The automated host setup currently targets Ubuntu/Debian
Linux environments with Python 3.12 available.

Ubuntu 24.04 LTS is the initial reference platform.

## Runtime requirements

Offline Kubernetes tests also require OpenSSL and kubectl with Kustomize.
They use synthetic inputs without a cluster.

- Python 3.12
- Node.js version specified in `.nvmrc`
- npm
- Git
- Make

Docker and Docker Compose will be required for container testing.

VS Code is the recommended development environment but is
not required to build or run the application.

## First-time setup

Clone the repository:

    git clone https://github.com/roguespyder/homelab-ops.git
    cd homelab-ops

Install host prerequisites:

    ./scripts/setup/preinstall.sh

Install application dependencies:

    ./scripts/setup/bootstrap.sh

The preinstall script installs host-level dependencies.

The bootstrap script creates the Python virtual environment,
installs application dependencies, and validates the project.

Both scripts are intended to be safely rerunnable.

## Load Node.js in a new terminal

    export NVM_DIR="$HOME/.nvm"
    source "$NVM_DIR/nvm.sh"
    nvm use

## Development servers

See [integrated dashboard](#integrated-dashboard) for normal startup and
[the walkthrough](phase-05.md) for credentials and demonstration mode.
Interactive backend docs are at http://127.0.0.1:8000/docs.

## Validation

Run the complete validation suite:

    ./scripts/validation/validate.sh

Individual validation commands:

    make test
    make lint
    make build

### Backend Validation

[Backend Validation](../.github/workflows/backend-validation.yml) runs on every
pull request targeting `main` and every push to `main`. Once the workflow is on
`main`, use **Actions → Backend Validation → Run workflow** for a manual run.

GitHub provides Ubuntu 24.04 and Python 3.12. Each job installs the locked
dependencies using pip, with downloads cached by lockfile. No homelab access,
secrets, Kubernetes cluster, GPU or external database is needed.

To reproduce the checks locally after bootstrap, run from the repository root

    cd backend
    .venv/bin/python -m pip install -r requirements-dev.lock
    .venv/bin/python -m ruff check .
    .venv/bin/python -m ruff format --check .
    timeout 60s .venv/bin/python -m pytest -v -o faulthandler_timeout=15

The local Codex sandbox can stall asyncio tests. If this happens, rerun the
same command outside the sandbox with approval. Pytest dumps thread stacks
after 15 seconds in a test. CI uses a 10-minute job timeout in place of the
local 60-second suite limit. Both environments retain strict asyncio mode
and treat warnings as errors.

For failures, open the PR's **Checks** tab or the run under **Actions**,
select **Backend checks** and expand the failed step to inspect its log.
If branch protection is enabled later, require **Backend checks** on `main`
and keep the trigger free of path filters so documentation-only PRs report
a result.

## Dependency management

Python development dependencies are captured in:

    backend/requirements-dev.lock

Frontend dependencies are locked using:

    frontend/package-lock.json

When intentionally updating Python dependencies, regenerate
the development lock file from the project virtual environment:

    backend/.venv/bin/python -m pip freeze \
        > backend/requirements-dev.lock

Frontend dependency changes must include the updated npm
lock file.

Production dependency locking will be introduced with the
container build implementation.

## Configuration

Use `.env.example` as the starting point for local
configuration.

    cp -n .env.example .env

Backend settings load from the repository .env or process
environment. The dashboard server uses its process environment only.

Do not commit API keys, passwords, private certificates,
Kubernetes credentials, or environment-specific secrets.

## Deployment roadmap

- Standalone Docker image
- Docker Compose
- GitHub Container Registry
- Kubernetes Helm chart
- Rancher Fleet GitOps
- Optional systemd service
- Versioned releases
- Automated installation
- Upgrade and rollback
- Uninstallation

These deployment methods are under development.

## Engineering requirements

All new application dependencies must be recorded in
version-controlled dependency manifests.

All supported installation procedures must be documented.

Environment-specific settings must be configurable without
modifying application source code.

Kubernetes, Prometheus, Ollama, OpenAI, and other external
services must remain optional integrations.

## Integrated dashboard

Use Node from .nvmrc. From frontend run the same checks as Frontend
Validation on PRs, main pushes and manual runs. Playwright adds headless
Chromium coverage of the production build with local HTTP fixtures.

    npm ci
    npm run lint
    npm run typecheck
    npm run build
    npx playwright install chromium --only-shell
    npm test

Use a private, random OPS_API_TOKEN in both server environments.
Keep it out of VITE_* variables. From backend run

    .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

From frontend after building run

    OPS_LOCAL_PROXY=1 API_PORT=8000 UI_PORT=5173 npm run serve

Open http://127.0.0.1:5173 and stop each process with Ctrl+C.
Match API_PORT to the backend port. Missing opt-in or token disables
protected operations. The Vite development server is for UI editing
only. Rebuild after changes. See [dashboard architecture](architecture/frontend.md).

For normal operation set OPS_DEMO_ENABLED=false. Leave OPS_DATABASE_PATH
unset for memory or supply a private SQLite file. OPS_PROVIDER_SLOTS
defaults to four. OPS_SCHEDULING_ENABLED defaults to false and requires
an interval on a configured policy. See [.env.example](../.env.example).
The bootstrap downloads Playwright's headless Chromium into the user cache.
Run npm run acceptance from frontend after building for the real application
check. It requires backend/.venv and runs in Frontend Validation too.
The repository validation script includes this check.

## Orion passive acceptance

Run manually on Linux with JSON-capable iproute2 installed. From the repo
root in Bash, use a loopback-only server. To repeat acceptance on the same
collector, stop the previous backend first. Set OPS_DATABASE_PATH to the
absolute path of its existing private SQLite file and retain the configured
exclusions. Verify the file before starting. If the check fails, stop and
correct the path. Never delete or reset the database.

    [[ "$OPS_DATABASE_PATH" = /* && -s "$OPS_DATABASE_PATH" && -f "$OPS_DATABASE_PATH" ]]

For a fresh isolated run only, set a temporary path instead.

    umask 077
    export OPS_DATABASE_PATH="$(mktemp -d)/inventory.sqlite"

With the chosen path, run the following.

    umask 077
    export OPS_API_TOKEN="$(openssl rand -hex 32)"
    export OPS_DATABASE_PATH
    export OPS_DEMO_ENABLED=false OPS_SCHEDULING_ENABLED=false
    export OPS_INTERFACES_ENABLED=true
    export OPS_ROUTES_ENABLED=true
    export OPS_NEIGHBORS_ENABLED=true
    (cd backend && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
    api_pid=$!
    api() { printf 'Authorization: Bearer %s\n' "$OPS_API_TOKEN" | curl --noproxy "*" -fsS -H @- "http://127.0.0.1:8000/api/v1/discovery/$1"; }
    curl --noproxy "*" -fsS --retry 10 --retry-connrefused --retry-delay 1 http://127.0.0.1:8000/api/v1/health
    api runs
    api providers
    for provider in interfaces routes neighbors; do api "providers/$provider/local/health"; done
    (cd frontend && npm run build && OPS_LOCAL_PROXY=1 API_PORT=8000 UI_PORT=5173 npm run serve)

Open http://127.0.0.1:5173 and use Discovery to check health and start
each enabled provider once. Compare Run history with the API after stopping
the UI with Ctrl+C. Compare timestamps with the initial history. Healthy
snapshots should succeed with zero errors and as many unresolved observations
as collected, including zero for empty snapshots. Expect no new assets.
Older partial runs retain their recorded errors and show unavailable counts.
Review [scope](architecture/discovery.md)
before collection. Protect the database as sensitive.

    api runs
    kill "$api_pid"
    unset OPS_API_TOKEN OPS_DATABASE_PATH OPS_INTERFACES_ENABLED OPS_ROUTES_ENABLED OPS_NEIGHBORS_ENABLED

### Offline hostname evidence

Optionally set `OPS_HOSTS_FILE` to a trusted local hosts-format file
(such as /etc/hosts) with IP then whitespace-separated aliases.
`OPS_HOSTNAME_MAPPINGS` accepts the same format with a leading exact
scope (`local/<interface>`). Use scoped records for link-local addresses.
Both allow # comments and ASCII DNS labels. Keep files outside Git.
Restart after changes. Demo ignores both. Unreadable files and invalid
records may leave names missing. No resolver is consulted.

File modification time dates each hint. Generic hosts records have
confidence 0.4 and scoped operator records 0.8. All matches are candidates
including historical addresses and conflicts. Observation identifiers
retain their own confidence and latest provenance per name and source.
Names never verify identity.

### Offline vendor hints

Set `OPS_IEEE_FILE` to a private UTF-8 CSV outside Git. Obtain authorized
MA-L, MA-M and MA-S exports manually from the IEEE Registration Authority.
Observe IEEE's applicable terms for use and redistribution. No allocation
data or license to redistribute it is included here. Combine exports
under one header retaining Registry, Assignment and Organization Name.
Assignment is 6, 7 or 9 hexadecimal digits respectively without separators.
Preserve leading zeros. Replace the file and restart to update.

Only globally administered unicast MACs get longest-prefix hints. Private
or conflicting assignments remain unknown. The assignee need not be the
device manufacturer. Local administration says nothing about randomization.
No download, external lookup, demo enrichment or identity match occurs.

## Operator launchers

Use the [development environment](#first-time-setup) and an existing
private high-entropy token at `~/.local/state/roguespyder-demo/token`
(mode 0600). Both scripts require that file. Keep state directories
private. The scripts bind loopback only and disable scheduling.

1. For historical inspection first confirm the expected nonempty file
   `~/.local/state/roguespyder-passive/inventory.sqlite`. Stop if missing
   or unexpected. Starting with a missing file can create a new database.
2. From the repository root run `./run_backend.sh` (defaults to passive).
   To simulate instead, stop the backend and use `./run_backend.sh demo`.
   Demo uses `~/.local/state/roguespyder-demo/demo.sqlite`.
3. Run `./run_frontend.sh` in another terminal. It checks backend health,
   builds using the pinned Node version and starts the local proxy.
4. Open [Network](http://127.0.0.1:5173/network). Check the mode and
   database path in the backend terminal. Search or expand **Show evidence**
   and compare **Run history**. Refresh only rereads storage. No new
   discovery is necessary. Stop each script with Ctrl+C.

Before starting passive mode optionally export absolute paths for
[hostnames](#offline-hostname-evidence) and [IEEE data](#offline-vendor-hints).
For [manual application checks](architecture/api.md#optional-endpoint-health)
set `OPS_MONITORING_ENABLED=true` and `OPS_ENDPOINTS_FILE` to an absolute
private JSON file path. Checks require separate authenticated backend
requests. Leave monitoring disabled for historical inspection.

### Inspect existing topology

With the [operator launchers](#operator-launchers) in passive mode, open
[Topology](http://127.0.0.1:5173/topology). Filter by route to inspect
gateways or membership to compare address and prefix timestamps. Select a
node or use Table, then expand Technical details for a recorded run.
Use Network sorted by scope to compare candidates. Leave Discovery idle.
See [Phase 06 acceptance](phase-06.md) for limits and synthetic coverage.

For launcher edits run `shellcheck run_backend.sh run_frontend.sh` with
ShellCheck 0.9.0 and the [validation suite](#validation) during development.
Neither launcher runs validation on startup.

For [optional Kubernetes configuration](kubernetes.md), use synthetic fixtures
and replace the transport in tests. Never run validation against a cluster.
Chromium acceptance also runs a separate synthetic Kubernetes backend with
the HTTP transport replaced, using the same loopback proxy and API.
