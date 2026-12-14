# Phase 05 — Discovery and Inventory Foundation

Phase 05 established the provider registry, asynchronous discovery lifecycle,
identity reconciliation, persistence, REST API and first operations dashboard.
The procedural synthetic walkthrough below preserves its historical local
acceptance evidence. Phase subletters refer to implementation work packages,
not runtime stages.

## Simulated walkthrough

Use the [development environment](development.md) and run each terminal section
from the repository root. Use a trusted single-user host. No external
services are required.

## One-time setup

With the project venv and Node version from .nvmrc available, create a
private local credential outside the repository. Exclusive creation fails
if the token already exists. Reuse your existing private token on restart.

    (umask 077
     mkdir -p "$HOME/.local/state/roguespyder-demo" &&
     backend/.venv/bin/python -c 'from pathlib import Path; import secrets; (Path.home()/".local/state/roguespyder-demo/token").open("x").write(secrets.token_hex(32))')
    (cd frontend && npm ci && npm run build && npx playwright install chromium --only-shell)

## Terminal 1

    cd backend
    state="$HOME/.local/state/roguespyder-demo"
    OPS_API_TOKEN="$(cat "$state/token")" OPS_DEMO_ENABLED=true \
    OPS_DEMO_DATABASE_PATH="$state/demo.sqlite" OPS_SCHEDULING_ENABLED=false \
    .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

## Terminal 2

    curl -fsS http://127.0.0.1:8000/api/v1/health
    cd frontend
    OPS_API_TOKEN="$(cat "$HOME/.local/state/roguespyder-demo/token")" \
    OPS_LOCAL_PROXY=1 API_PORT=8000 UI_PORT=5173 npm run serve

Open http://127.0.0.1:5173. Check the simulated health label. A fresh
database has no assets or runs. In Discovery check health and start the
passive simulated inventory. The provider generates fictional hardware
and service evidence locally without I/O. Expect six online assets
(router, switch, access point, compute node, storage and service).
Inspect Assets and Run history. Repeat for two observations per asset.
Stop with Ctrl+C in both terminals. Restart with the same path to recover
history. To reset safely, stop first and choose a **new unused filename**
for OPS_DEMO_DATABASE_PATH. Keep previous files. Omit that setting
including from .env for an ephemeral demo. See [isolation](architecture/persistence.md).

## Evidence and limits

After setup run ./scripts/validation/validate.sh. Local acceptance covered
192 backend tests, ten dashboard and boundary tests plus one real Chromium
workflow using private temporary storage, ephemeral ports and a random token.
Two manual runs preserved six UUIDs and twelve observations. Run history,
mobile details and browser recovery were verified across backend restart.
Ruff, ESLint, TypeScript and the production build passed.

The suite exercises registry, asynchronous contracts, policy, shared
orchestration limits, overlap rejection, cooperative cancellation, scheduler
shutdown, identity conflicts, transactional storage and API authorization.
The demo has no interval and performs no startup discovery. Review added
immediate duplicate-click protection and two-way database mode checks.
The browser test covers Chromium only. Local trust, single-process jobs,
bounded polling and provider cooperation remain limitations. See
[security](architecture/security.md), [browser behavior](architecture/frontend.md)
and the [provider handoff](architecture/discovery.md#phase-06-handoff).


## Phase 05J visual acceptance

Repeat the original workflow with the rebuilt dashboard. Verify six
device types, name search, filters, page sizing, local timestamps and
readable history. Expand Technical details and copy an asset UUID.
Check planned navigation and the simulation label at desktop and mobile
widths. Review [UI conventions and limits](architecture/frontend.md).

The extended Chromium workflow checks 1920, 1440, 1280, 768 and 390 px
widths. Set OPS_SCREENSHOTS to an absolute private temporary directory
outside the checkout for optional PNG captures during npm run acceptance.
Only the isolated simulated workflow should supply screenshot data.
