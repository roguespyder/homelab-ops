# Development Environment

## Supported development platform

The automated host setup currently targets Ubuntu/Debian
Linux environments with Python 3.14 available.

Ubuntu 24.04 LTS is the initial reference platform. Install stable Python 3.14
separately and make python3.14 available on PATH (or set OPS_PYTHON to
its absolute path). Keep the system Python intact. Before upgrading an
existing checkout, move its old backend/.venv aside and rerun bootstrap.

## Runtime requirements

Offline Kubernetes tests also require OpenSSL and kubectl with Kustomize.
They use synthetic inputs without a cluster.

- Python 3.14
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
[the walkthrough](05-Discovery-and-Inventory-Foundation.md) for credentials and demonstration mode.
Interactive backend docs are at http://127.0.0.1:8000/docs.

## Validation

Run `./rs_validate_app.sh` from the root or call it by path from another
directory. Use one mode per run. `--help` lists the choices.

| Mode | Checks |
| --- | --- |
| Default or `--full` | asyncio and loopback preflight, shell checks, backend, frontend, simulated full-stack acceptance, Helm and Git whitespace |
| `--quick` | Shell checks, pip check, Ruff lint and formatting, ESLint, standalone TypeScript and Git whitespace. No builds, tests or chart downloads |
| `--backend` | pip check, Ruff lint and formatting, pytest with a 60-second timeout |
| `--frontend` | ESLint, TypeScript and production build, then Playwright against that build |
| `--helm` | Strict lint, negative cases, profile rendering, chart assertions and Kubernetes schema validation |

The [shared pipeline](../scripts/validation/validate.sh) still runs the
application checks for bootstrap. The production build already runs TypeScript.
Full mode runs each suite once, including intelligence tests within pytest.
Use `make test`, `make lint` or `make build` for individual tasks.

Run full acceptance on a host with loopback sockets and the development
dependencies above. Frontend checks use Node and npm, loading NVM when
available. [Chart validation](../scripts/ci/chart.py) uses the backend
virtual environment, curl and network access to fetch digest-checked Linux
amd64 Helm and kubeconform tools and pinned schemas. No global Helm install,
cluster access, live inference or deployment is required.

Frontend Playwright tests own blocking responsive regressions using fixed
fixtures and explicit viewport checks. Full-stack acceptance keeps its viewport
matrix and reports document-width overflow with the route, viewport width and
measured document width as a non-blocking layout diagnostic. The integrated
backend, authentication, discovery, persistence and browser interaction checks
remain blocking. Full-stack geometry depends on runtime data and environment,
so its diagnostic cannot replace deterministic layout regressions or establish
that the known Workloads overflow is fixed.

Shell checks parse tracked and non-ignored untracked Bash scripts. ShellCheck
also checks the two launchers and validator scripts when installed. Git checks
cover staged and unstaged diffs. Missing required tools fail the run. Optional
ShellCheck can skip, as can checks blocked by a failed prerequisite. Independent
checks continue and the first failure sets the exit code.

The launcher streams output and saves a private, timestamped log under
`$HOME/logs/roguespyder-ops`. Set `RS_VALIDATION_LOG_DIR` to a writable
directory outside Git to override it. Each run removes its own temporary
directory on exit. Review logs for sensitive details before sharing.

[Backend Validation](../.github/workflows/backend-validation.yml) checks the
launcher with isolated stand-ins for application and Helm commands. Run
`backend/.venv/bin/python -m unittest -v scripts.validation.test_validator`
from the root to reproduce that step. The regression tests exercise execution
outside the checkout, failures, logging and interruption without rerunning
application suites. Use full mode separately to exercise real subprocesses.

### Backend Validation

[Backend Validation](../.github/workflows/backend-validation.yml) runs on every
pull request targeting `main` and every push to `main`. Once the workflow is on
`main`, use **Actions → Backend Validation → Run workflow** for a manual run.

GitHub provides Ubuntu 24.04 and Python 3.14. Each job installs the locked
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
Follow the [release checks](releases.md#checks-and-trust-boundaries) for
the latest PR revision. Keep triggers free of path filters so documentation
PRs also report a result.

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

The backend image filters test and lint tools from the locked Python set.
The frontend build uses `npm ci`. See [container evaluation](containers.md).

## Configuration

Use `.env.example` as the starting point for local
configuration.

    cp -n .env.example .env

Backend settings load from the repository .env or process
environment. The dashboard server uses its process environment only.

Do not commit API keys, passwords, private certificates,
Kubernetes credentials, or environment-specific secrets.

## Deployment

See [installation status](installation.md), [private releases](releases.md)
and the [Helm and Fleet guide](helm.md) for prerequisites, acceptance and
rollback. Publishing and deployment are separate operator actions.

## Phase 15 Work Package B

From the repository root, use the installed backend virtual environment and
frontend dependencies. The dialogue tests use mocked Ollama and OpenAI
transports and synthetic discovery. The browser test uses fixture state.

```sh
(cd backend && .venv/bin/python -m ruff check . && .venv/bin/python -m ruff format --check .)
(cd backend && .venv/bin/python -m pytest -v tests/test_conversations.py tests/test_intelligence.py tests/test_store.py)
(cd frontend && npm run lint && npm run typecheck && npm run build)
(cd frontend && npm test -- tests/intelligence-proxy.spec.ts src/features/assistant/AssistantPage.spec.tsx)
(cd frontend && npm test -- tests/dashboard.spec.ts --grep 'conversation evidence')
```

Run `./rs_validate_app.sh` for the independent checkpoint on a host that
allows loopback listeners and asyncio wakeups. The integrated simulation
covers application startup and functional acceptance. The deterministic
browser fixtures check dialogue, evidence navigation, confirmation,
rejection, execution progress and switching during inference. Full-stack
viewport geometry remains diagnostic. These checks require neither live
discovery nor real inference credentials.

### Phase 15 Work Package C acceptance

Work Package C covers AI provider settings under #137 and #128. Run
the targeted tests and frontend build before the independent validation.

```sh
(cd backend && .venv/bin/python -m pytest -v tests/test_provider_configuration.py tests/test_conversations.py tests/test_intelligence.py tests/test_store.py)
(cd frontend && npm run build && npm test -- tests/intelligence-proxy.spec.ts tests/dashboard.spec.ts --grep 'intelligence proxy|AI settings|demo provider settings')
```

For live acceptance, use an authorized non-demo instance with the
[deployment settings](configuration.md#assistant) and restricted egress.
Open Settings as an operator. Discover models on an approved Ollama
origin, select an installed model, save, and test connectivity. Verify an
Assistant turn and historical provider/model labels across a switch to
deterministic. Confirm that an unavailable authorized provider leaves
recorded assessment available. Restart with the same database and
confirm the runtime choice persists, then reset and check that the
deployment defaults return. If separately authorized, configure an
external OpenAI Secret reference and test the selected model with
**Test saved connection**. This is a metadata call. Skip Assistant
inference against OpenAI in this acceptance procedure. In demo,
verify settings remain read-only and no provider calls occur.

### Phase 15 Work Package D implementation checkpoint

Work Package D adds the authenticated integration summary and explicit
connectivity check endpoint, batch execution for eligible passive/API
providers, and integration status in Settings. Discovery summaries use the
existing durable run store. Runtime credentials, endpoints and scope remain
deployment managed; see [configuration](configuration.md), [API contracts](architecture/api.md#integration-management)
and [security boundaries](architecture/security.md).

Assistant integration checks and discovery are A1 proposals and require the
operator's existing explicit confirmation. pfSense and Omada management reads
remain unsupported. This records implementation only: automated validation
and human/live acceptance are separate. Live provider connectivity, authorized
network discovery and responsive UI acceptance have not been performed here.

## Remaining roadmap

- **Phase 15** adds conversational AI with persistent conversations,
  provider selection and configuration workflows for Ollama, OpenAI,
  Prometheus, Alertmanager and Kubernetes. Work Package B provides bounded
  follow-ups, evidence grounding and controlled application actions.
  Work Package C provides centralized AI provider and model management.
  Work Package D covers infrastructure integration management and remaining
  connectivity tests.
- **Phase 16** completes remaining functionality, Settings, Events, UX
  polish, security, performance and comprehensive source documentation.
- **Phase 17** runs final local acceptance and one production release to
  Kubernetes. No intermediate Kubernetes deployments.

See the [Phase 16A checkpoint and Phase 16B handoff](16-Application-Hardening.md) for the
verified issue dispositions and documentation work reserved for the next
package.

## Planned sprint for architecture and source documentation

Review all first-party application source, operational scripts, infrastructure
configuration, tests and CI/CD workflows. Use a direct engineering voice.
Explain why a constraint matters and what breaks if we change it.

Acceptance criteria

- Account for every area in a review checklist. Explain module and component
  responsibilities, public functions, interfaces, decisions and tradeoffs.
- Trace security boundaries, non-obvious algorithms and data transformations.
  Describe failure handling, fallbacks, concurrency, startup and shutdown.
- Document configuration and prerequisites. Check updated architecture diagrams
  against code and walk through runbooks using safe fixtures.
- Remove misleading or obsolete comments. Review examples for secrets and
  machine-specific assumptions. Verify links and record remaining gaps.

## Engineering requirements

Track deliverables with issues in **RogueSpyder Engineering** (owner
`roguespyder`, project #1). Use a feature branch and link the issue in
the PR. Check applicable branch rules before merging.

All new application dependencies must be recorded in
version-controlled dependency manifests.

All supported installation procedures must be documented.

Environment-specific settings must be configurable without
modifying application source code.

Kubernetes, Prometheus, Ollama, OpenAI, and other external
services must remain optional integrations.

### Operational scripts

Keep frequent commands at the repository root. Prefer `rs_` for new entry
points and keep implementation details in the existing script directories.
Track reusable scripts in Git. Exclude credentials, logs, generated artifacts
and machine-specific configuration. Discover or configure infrastructure
topology externally.

Group related steps in a single command block with live output. Proceed
autonomously within the authorized scope and reserve prompts for decisions
or permissions that are actually needed. Follow the [security model](architecture/security.md).

### Phase closeout

1. Finish the functional implementation against the linked issue.
2. Run automated validation and applicable acceptance. Record what ran.
3. Review architecture, security and maintainability.
4. Check comments and docstrings for clear explanations of intent.
5. Update architecture and operational guides.
6. Review staged, unstaged and untracked files, ignore rules and whitespace.
7. Review the changes and obtain explicit authorization before committing
   and pushing. Respect branch protection and the issue-linked PR workflow.
8. Verify applicable CI/CD runs for the reviewed revision.
9. Record the Git checkpoint, acceptance evidence and remaining limitations.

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
as collected, including zero for empty snapshots. Expect no new verified assets in this configuration. Network and Assets
can still show provisional candidates. Enable `OPS_LOCAL_HOST_ENABLED=true`
for a local installation record. In that case expect one additional
reconciled observation on a successful Interfaces run with a machine ID.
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

### Restart after the Phase 14 update

Use Ctrl+C in the foreground frontend terminal, then in the backend terminal.
Wait for each to exit. Back up the stopped private inventory, including any
SQLite sidecar files, and preserve the existing token. From the repository
root check that the passive database exists and start the backend.

```bash
test -s "$HOME/.local/state/roguespyder-passive/inventory.sqlite" && ./run_backend.sh passive
```

Wait for startup. In a second terminal at the repository root run
`./run_frontend.sh`. It rebuilds the browser bundle and checks the backend.
Open [Assets](http://127.0.0.1:5173/assets). Historical candidates should
appear immediately. Run **Discovery → Local interfaces** once to collect
[execution host evidence](configuration.md#local-inventory). Repeat to check
identity stability. Neither launcher contacts the cluster on startup for
discovery. The operator retains process ownership in both terminals.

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
See [Phase 06 acceptance](06-Passive-Network-Evidence.md) for limits and synthetic coverage.

For launcher edits run `shellcheck run_backend.sh run_frontend.sh` with
ShellCheck 0.9.0 and the [validation suite](#validation) during development.
Neither launcher runs validation on startup.

For [optional Kubernetes configuration](kubernetes.md), use synthetic fixtures
and replace the transport in tests. Never run validation against a cluster.
Chromium acceptance also runs a separate synthetic Kubernetes backend with
the HTTP transport replaced, using the same loopback proxy and API.

## Phase 21 release operations

Phase 21 policy and operator procedures are in
[deterministic operations](phase-21-release-automation.md). Codex source work
must stop after its authorized feature-branch commit. Validation, merge,
publication and deployment are separate operator actions with SHA-bound
receipts and state.
