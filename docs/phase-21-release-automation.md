# Phase 21: deterministic operations

Phase 21 separates source edits from operator validation and release actions.
Codex source work ends at a feature branch commit. The operator runs the
validation command below, reviews its SHA-bound receipt, and then runs the
release command from the same clean feature commit.

## Operator configuration

Copy `config/ops.env.example` to `$HOME/.config/roguespyder/ops.env`, replace
placeholders with approved topology values, and set mode `600`. Keep tokens and
passwords out of this file. Separate host-specific files can be selected with
`RS_OPS_CONFIG`. State, receipts, logs and encrypted backups are stored under
`$HOME/.local/state/roguespyder` with private directory permissions.

## Validation, merge and publication

`./rs_validate_app.sh --full` runs backend tests and static checks, frontend
lint/typecheck/build, Playwright, simulated full-stack acceptance, repository
and release regressions, Helm/schema checks, and available shell checks. It
records a passing JSON receipt only after all required stages finish with zero
status. Receipts name the exact HEAD commit.

`./rs_release_app.sh --status` reads local transaction state.
`--resume` (the default) pushes the feature branch, creates or reuses its PR,
waits for required checks, squash merges, then synchronizes local main.
`--merge-only` provides the automation-only merge path without changing app or
chart versions. `--publish` additionally dispatches the existing private
release workflow and retrieves its evidence archive. Publication needs the
existing private evidence repository credentials configured in GitHub Actions.

## Backup and recovery

`./rs_backup_app.sh` creates an encrypted AES256 GPG archive, decrypts it into
restricted RAM-backed storage, compares bytes, and restores SQLite into an
isolated temporary database to verify integrity and table counts. It writes a
receipt with deployment revision, PVC identity, timestamp, scope and checksum.
Use `--sqlite-only` only to record limited SQLite recovery. This does not
recover other PVC files. Full-scope receipts require an approved operator
`RS_PVC_BACKUP_COMMAND` that exports the whole PVC off-node; deployment refuses
SQLite-only receipts. The export must be independently restorable before use.
Never restore into the live PVC. GPG prompts for a passphrase; no passphrase is
accepted through configuration or command-line arguments.

`./rs_deploy_homelab.sh` loads mode-600 external config, holds a deployment
lock and logs outside the repository, then delegates to the established guarded
Kubernetes deployment. It requires fresh full-scope backup evidence and keeps
its explicit interactive backup and browser trust confirmations. Existing
release evidence, K3s encryption, TLS, Ollama, Helm, SQLite preservation,
authenticated frontend, health and rollback gates remain in force.

## External validation and merge commands

Run on the trusted development host (Orion), not from an AI source-editing
session:

```sh
./rs_validate_app.sh --full
./rs_release_app.sh --merge-only
```

For a private image publication, after reviewing the merge and authorizing it:

```sh
./rs_release_app.sh --publish
```
