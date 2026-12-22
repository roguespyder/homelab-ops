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

## Phase 20 publication and guarded acceptance

Candidate application v0.1.0-alpha.7, chart 0.1.0-alpha.8. Alpha.6 is immutable.
Run publication from synchronized main after merge. The transaction marker
binds dispatch to a unique workflow title, commit and version. Repeat
`./rs_release_app.sh --publish` to resume evidence retrieval. If registration
never occurs, inspect Actions for the recorded transaction before any retry.
Never delete a marker merely because a run has not registered.

Review the resulting exact-digest scanner reports and SBOMs against vendor
advisories. Record an authorized issue #166 comment containing
`Security reassessment approved`, the version, source revision and both
image digests only after actual review. Deadline remains January 13, 2027.

Set RS_ARTIFACT_DIR and RS_RELEASE_RUN_ID from the publication output in the
external configuration. Configure the approved off-node PVC export and
run `./rs_backup_app.sh`. Set RS_BACKUP_RECEIPT to its resulting JSON receipt.
Then run `./rs_deploy_homelab.sh` and complete the interactive confirmations.
Verify authenticated discovery, dashboard counts, network CRUD and manual scan
only on authorized ranges. Check data after restart. The deployment script
runs live acceptance and rolls back Helm on failure. For operator rollback,
use Helm history to identify the previous healthy revision and run
`helm --kube-context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" rollback "$RS_RELEASE" <revision> --wait --timeout 10m`.
Restore data only using the separately verified backup recovery procedure.

LAN discovery is disabled by default. To authorize the example private LAN,
create a private external JSON file and set RS_LAN_VALUES_FILE to its path:

```json
{"enabled":true,"authorizedNetworks":["192.168.2.0/24"],"excludedNetworks":[]}
```

The chart grants TCP 443 and 80 only to authorized CIDRs. Excluded CIDRs
must be contained within each authorized CIDR for Kubernetes ipBlock rules.
The service rejects scan ranges overlapping an exclusion. Configure smaller
non-overlapping networks if needed. Enable each configured network explicitly
in the UI. TCP refusal is reachability evidence; filtered hosts may remain
unknown. No privileged networking is required.
