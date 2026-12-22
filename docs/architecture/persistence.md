# Persistence architecture

SQLite stores inventory, immutable observations, discovery results and
Assistant conversation/action records. A file-backed database survives process
restart; an omitted path uses ephemeral in-memory storage. The application
uses one connection worker and one backend writer process. Do not run multiple
backend replicas against the same SQLite file.

## Transaction contract

Call `Store.transact()` with a synchronous callback. The repository object is
valid only during that callback. Keep all dependent reads and writes together;
do not retain the repository, perform external I/O or await from the callback.
The store uses `BEGIN IMMEDIATE`, so read-modify-write operations are serialized.
Callback exceptions roll back. A cancelled await cannot stop work already
executing on the worker; closing the store drains it. Lock contention beyond
SQLite's configured busy timeout raises instead of silently dropping work.

The first transaction initializes supported schema state. Unsupported schema
versions and invalid persisted records fail closed. Take a protected backup
before upgrades or recovery work. There is no automatic destructive migration
or retention policy.

## Display-name update outcomes

`backend/app/inventory/display_names.py:save_display_name()` is called by both
the Operations API (`operations.rename`) and confirmed Assistant action
(`ActionService.rename`). The caller owns the active transaction. It reads the
current cached catalog entry and then:

| Return | Exact meaning | API/action behavior |
| --- | --- | --- |
| `None` | Requested asset ID is not in the current catalog | Operations route maps it to HTTP 409; Assistant fails the proposal. |
| `False` | Entry is not editable, or supplied revision differs from current revision | Same conflict behavior. Refresh/re-propose; do not retry stale input. |
| `DisplayName` | Alias (including `None` to clear) was issued to the repository using the current revision | Response contains accepted alias and next revision (`current + 1`). |

`DisplayName` validation rejects extra fields, non-printable/blank aliases,
values longer than 80 characters and invalid revisions before writing. A valid
alias is trimmed. `SQLiteRepositories.set_display_name()` stores the value and
increments the revision. Reset keeps the revision counter so an older editor
cannot overwrite a later value. Repository/database errors are not converted to
these return values; the caller's transaction rolls back and the API's error
handling applies. The API conflict message groups absence/ineligibility/stale
revision into HTTP 409, while the helper preserves their distinct internal
meanings.

## Catalog and network projections

The operator catalog combines verified assets with passive candidates for
presentation. Candidate display IDs are deterministic projections, not stored
asset UUIDs or reconciliation identifiers. The network projection derives
scoped candidates from stored observations and caches by database revision.
Neither a display row nor cached projection is evidence of current availability.
Operator aliases live in a separate table and are not written into provider
observations or reconciliation indexes.

## Assistant records

Runtime provider selection stores only validated non-secret settings. Provider
credentials, deployment policy and network access remain external. Conversations
and action audit are separate from infrastructure history. Deleting a
conversation does not delete observations. Approved/running actions are
protected from unsafe duplicate execution; interrupted actions are surfaced
for operator review.

## Failure investigation

Check the configured database path, ownership, mount mode, free space and
backend logs without printing secrets or raw sensitive data. Preserve the
original database before any repair. Verify recovery with an authenticated
read and a safe application-level write/readback only when authorized. See
[troubleshooting](../troubleshooting.md#persistence-problem) and
[configuration](../configuration.md).

## Operator inventory

The catalog joins verified assets with a presentation-only projection of
passive candidates. Search and paging happen over the normalized catalog view;
projected candidate IDs are not durable asset IDs. Aliases use separate subject
keys and do not change observation provenance or identity indexes. See
[application flows](application-flows.md).

## Network evidence

Network/topology rows are derived from retained observations and cached by
repository revision. They preserve interface scope, source and timestamps.
Rebuilding the cache is safe but may read all retained history. A cache result
is not evidence of present reachability. See
[discovery](discovery.md) and [Phase 06](../06-Passive-Network-Evidence.md).

Phase 20 stores authorized network configuration, device inventory and scan
records in a permission-restricted sidecar JSON file. It does not alter SQLite
schema version or rewrite existing observations. See
[Network Discovery](../20-network-discovery.md).
