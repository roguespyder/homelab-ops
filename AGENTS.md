# RogueSpyder Ops engineering guide

## Codex operating policy

Codex may inspect repository files, create feature branches, modify source and
test files, update documentation, review source diffs, and commit to the feature
branch when the task authorizes it.

Codex must not execute tests or validation suites, build applications or
containers, start development servers, push branches, create or merge pull
requests, monitor CI, publish releases, deploy applications, modify live
infrastructure, or spawn agents. After an authorized commit, stop and report
the branch, commit, changed files, known limitations, and validation command.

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
- Work autonomously within the approved scope. Group related commands into
  one block and keep live output visible. Ask only when a decision or
  permission is actually needed. Keep infrastructure topology configurable.
- Track reusable scripts in Git. Put frequent operator entry points at the
  root, preferably with an `rs_` prefix for new ones. Keep their internals
  under the established script directories. Keep credentials, execution
  logs, generated artifacts and machine-specific settings out of Git.
- Keep documentation brief. Update the relevant architecture or operational guide
  when decisions or behavior change. Link to existing guidance, including the
  [development guide](docs/development.md), to avoid duplication.

## Phase closeout

Follow the [closeout checklist](docs/development.md#phase-closeout) in order.
Implement the feature, validate it and run applicable acceptance, then review
architecture, security and maintainability. Polish comments and docstrings,
update guides and clean up the working tree. After review and explicit
authorization, commit and push through the protected branch and PR workflow.
Verify CI/CD, then record the checkpoint and outstanding limitations.
