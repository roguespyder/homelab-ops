# Development Environment

## Supported development platform

The automated host setup currently targets Ubuntu/Debian
Linux environments with Python 3.12 available.

Ubuntu 24.04 LTS is the initial reference platform.

## Runtime requirements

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

Backend:

    make backend

Frontend, in a separate terminal:

    make frontend

Local endpoints:

- Frontend: http://localhost:5173
- Backend: http://localhost:8000
- API documentation: http://localhost:8000/docs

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

    cp .env.example .env

The example configuration describes the planned application
configuration interface. Not all settings are implemented yet.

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
