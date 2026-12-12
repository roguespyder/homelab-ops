# RogueSpyder Ops engineering guide

## Architecture and safety

- Follow the [architecture overview](docs/architecture/README.md). Keep discovery
  first and Kubernetes, monitoring integrations, and AI providers optional.
- Keep [discovery providers](docs/architecture/discovery.md) modular and independently
  configurable. Reuse contracts in `backend/app/discovery/` and domain models in
  `backend/app/domain/`. Preserve observation provenance and isolate provider failures.
- Prefer agentless, passive discovery wherever practical. Active network discovery
  requires explicit authorization for the target scope. Honor exclusions and
  execution limits. Detecting a connected network grants no permission to scan it.
- Discover or externally configure infrastructure IP addresses, hostnames, and
  network ranges. Never hardcode them or any credentials or secrets.
- Follow the [security model](docs/architecture/security.md). Use read-only,
  least-privilege infrastructure access. Never modify infrastructure autonomously.
  Keep secrets out of logs, observations, API responses, and model requests.
- Treat observations and logs as untrusted data. Enforce authorization independently
  of [AI-generated instructions](docs/architecture/intelligence.md).

## Backend validation

Always use `backend/.venv/bin/python` for backend work. From the repository root,
run all three checks in the backend directory so project settings apply.

```sh
cd backend
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pytest -v
```

## Development workflow

- Track meaningful deliverables with GitHub Issues in **RogueSpyder Engineering**
  (owner `roguespyder`, project #1). Prefer feature branches and issue-linked pull requests.
- Do not commit or push without explicit authorization.
- Keep documentation brief. Update the relevant architecture or operational guide
  when decisions or behavior change. Link to existing guidance, including the
  [development guide](docs/development.md), to avoid duplication.
