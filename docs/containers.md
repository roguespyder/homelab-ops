# Local container evaluation

Phase 10 dashboard #114 merged as `ac05a75` with matching trees and
green push CI. #112 remains open. Track Phase 11 in #115.

Use a trusted local host with Docker Compose v2. Keep the default
loopback binding. Packaged access uses HTTP Basic for one operator and
a different backend bearer secret. This is local evaluation only.
The [development proxy](architecture/frontend.md) has its own local
trust assumptions. Neither model provides multi-user authorization.

From the repository root choose a **new dedicated private directory**
outside Git. Do not reuse an operator database, home directory,
administrator kubeconfig or Docker socket. The private parent must
remain mode 0700. The individual secret files inside it must be readable
by the different non-root container users.

```sh
export OPS_PACKAGE_ROOT="$(mktemp -d)"
export OPS_PACKAGE_CONFIG="$OPS_PACKAGE_ROOT/config"
export OPS_PACKAGE_SECRETS="$OPS_PACKAGE_ROOT/secrets"
mkdir -m 755 "$OPS_PACKAGE_CONFIG" "$OPS_PACKAGE_SECRETS"
openssl rand -hex 32 > "$OPS_PACKAGE_SECRETS/api_token"
openssl rand -hex 32 > "$OPS_PACKAGE_SECRETS/browser_password"
chmod 444 "$OPS_PACKAGE_SECRETS/api_token" "$OPS_PACKAGE_SECRETS/browser_password"
export COMPOSE_PROJECT_NAME=ops_evaluation
docker compose --env-file /dev/null up --build -d --wait
docker compose --env-file /dev/null ps
```

Keep these paths for subsequent commands. For persistence across host
reboots choose a durable private parent instead of temporary storage.
Open http://127.0.0.1:8080 as operator with the browser_password file
value. Never enter api_token in the browser. Choose Discovery and run
Simulated inventory. The default network isolates the backend. The
single backend stores demo.sqlite and inventory.sqlite separately under
/data on a named volume. Readiness checks SQLite and frontend connectivity.

## Optional integrations

Stop the evaluation stack first. Place only reviewed private configuration
in the dedicated config directory, readable by UID 10001. Write
integrations.env there with **paths only**, for example

```text
OPS_KUBERNETES_FILE=/config/instances.json
OPS_TELEMETRY_FILE=/config/sources.json
```

Omit unused variables. Follow [Kubernetes access](kubernetes-access.md),
[telemetry](08-Telemetry-and-Observability.md), [application](09-Application-and-Service-Discovery.md) and
[network](10-Network-Infrastructure-Evidence.md) guidance. Use container paths inside configuration.
The following overlay disables demo and permits outbound traffic.
Use only after independently authorizing each destination.

```sh
docker compose --env-file /dev/null -f compose.yaml -f compose.integrations.yaml up --build -d --wait
```

## Backups, upgrades and removal

Retain the same project name and file arguments throughout. Stop writers
before backup. Copy the entire directory including SQLite sidecars to a
new private destination. Store configurations and secrets separately.

```sh
docker compose --env-file /dev/null stop
mkdir -m 700 "$OPS_PACKAGE_ROOT/backup"
docker compose --env-file /dev/null cp backend:/data/. "$OPS_PACKAGE_ROOT/backup/"
docker compose --env-file /dev/null down
```

Down preserves the volume. Rebuild from the desired reviewed revision
using the original up command. For rollback start from the prior revision
and restore the matching backup into a **new** project volume before
starting services. Use the original secret paths and a fresh project name.

```sh
export COMPOSE_PROJECT_NAME=ops_restored
docker compose --env-file /dev/null build
tar -C "$OPS_PACKAGE_ROOT/backup" -cf - . | docker compose --env-file /dev/null run --rm --no-deps -T backend python -c 'import sys,tarfile; tarfile.open(fileobj=sys.stdin.buffer,mode="r|").extractall("/data",filter="data")'
docker compose --env-file /dev/null up -d --wait
```

For permanent removal after verifying backups, run down with -v only
for the intended evaluation project. Never prune shared Docker resources.

## Runtime bases

Both build and runtime stages use digest-pinned Alpine images. Runtime
packages are upgraded from the matching Alpine release before copying the
application. Python 3.14 and Node 24 retain the existing numeric users, health checks and SQLite
volume. The backend lock installs binary wheels on both glibc and musl.
Optional Linux snapshots require JSON-capable iproute2, which is absent
from the minimal runtime. BusyBox ip is detected as unavailable.

## Disposable acceptance

From the repository root run
`backend/.venv/bin/python scripts/validation/containers.py` with an
authorized local Docker socket. #115 local results were 19.12 seconds
to healthy, backend 337497302 bytes and frontend 237314408 bytes.
One Docker stats sample showed 59.82 MiB and 31.1 MiB respectively.
The disposable project passed demo restart, isolation and synthetic
telemetry checks. These are local image sizes before registry compression.
