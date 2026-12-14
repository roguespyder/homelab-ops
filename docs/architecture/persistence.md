# Inventory persistence

Pass Settings.database_path (OPS_DATABASE_PATH, a writable local file in
a private existing directory) to SQLiteStore. Omit it for isolated,
ephemeral SQLite. Both modes enforce the same constraints with no server
or additional dependency. Use local storage with SQLite JSON support.
Protect files and backups as sensitive inventory.

Await Store.transact with a synchronous callback using [Repositories](../../backend/app/persistence/contracts.py).
Keep all dependent reads and writes in that callback. Never retain a session,
perform external I/O or await inside it. Inventory saves replace one UUID
and its exact type/value/scope index. Different assets can share evidence.
History appends immutable observations (optional asset foreign key) and
provider results under unique UUIDs. Validated JSON preserves domain values.
UTC sort keys order history newest first with UUID ties. Repository asset pages use
UUID order and literal name substrings, limit 1–100. The dashboard uses the
[operator catalog](#operator-inventory) instead.

One worker owns each connection. BEGIN IMMEDIATE serializes even reads
across stores to protect read-modify-write operations. Contention beyond
SQLite's default busy timeout fails. Exceptions roll back the callback.
Cancelling an await cannot abort work already executing. Await close to
drain and release the worker. First transaction initializes schema version
1 via user_version. Unsupported versions and invalid records fail closed.
Back up before future explicit migrations.

This favors consistency over throughput. Search scans JSON and history
has no retention policy. A PostgreSQL adapter could implement the same
callback contracts with serializable transactions and conflict retries.

## AI runtime configuration

An additive v1 `ai_configuration` table stores at most one validated
provider selection with enablement, model and approved Ollama origin.
A transaction replaces or deletes the whole record. The application
publishes a new provider snapshot after commit. Credentials, deployment
policy and connectivity results remain outside this record. Runtime
settings survive restart when using a file database. Demo never loads or
writes this record. See [configuration precedence and reset](../configuration.md#assistant).

## Simulation isolation

OPS_DEMO_ENABLED selects in-memory storage unless OPS_DEMO_DATABASE_PATH
is explicitly supplied. OPS_DATABASE_PATH remains reserved for normal
inventory. The factory refuses matching paths. Demo storage exclusively
creates a private file or opens an existing marked database. The SQLite
application_id is 0x5253444D for simulation and zero for normal inventory.
The transaction checks this before schema initialization or repository use.
A marker guards against mistakes, not hostile filesystem access. Use a
private existing directory without symlinks. Never repurpose an existing file.

## Network evidence

Network and topology share a read-only projection of interface, route and
neighbor rows. The first read after startup or writes rebuilds it inside
one transaction. Connection change counts and SQLite data_version detect
local and external writes. Discard results after writes including rollback.
Offline hints load separately on restart. The original v1 history remains intact.
One candidate represents a collector instance,
interface scope and MAC, or a separate IP set when MAC is absent.
Different links stay separate even on one host. Shared historical IPs
within scope flag ambiguity indefinitely, including DHCP reuse. Only
existing reconciled associations can establish verification. Cache state
and timestamps describe evidence and never imply availability.

Cold reads and retained memory scale with history. Warm reads still filter
and sort projected rows. Membership compares each unique address with
prefixes in its own scope. The synthetic regression requires a single
history traversal for 20 reads of 2,000 sightings. Historical prefixes
can outlive reconfiguration. Directed broadcasts use scoped IPv4 prefixes
shorter than /31 or explicit broadcast routes. Loopback, unspecified,
multicast and broadcast evidence remains visible without device promotion.
No physical link, end-to-end path or present reachability is established.

## Operator inventory

[Catalog](../../backend/app/inventory/catalog.py) combines verified assets
with remaining passive candidates. A deterministic UUID derived from the
existing scoped device key routes to a candidate. It never becomes a stored
asset UUID or a matching identifier. IP-only rows represent sightings and
can span different occupants of the same address. A verified association
uses the existing asset row. An ambiguous device stays separate.

The first transaction checks the simulation marker and schema version,
then creates the optional display_names table if missing. This additive
v1 upgrade needs no data rewrite. Older readers ignore it. Back up the
stopped database before switching versions. Names use separate subject
keys for asset UUIDs and scoped MAC candidates. BEGIN IMMEDIATE protects
revision comparison and update together. Clearing a name preserves its
revision. Conflicting links suppress their alias. Retired candidate names
never transfer to another subject, even after verification.

The cached catalog is per application and database revision. Cold reads
scale with retained assets and passive history. Warm searches scan the
normalized fields and sort matches before paging. No operator names are
written to observations, the identity index or run history.

The same additive v1 initialization creates a `conversations` table. It
stores bounded serialized chat messages and lifecycle timestamps keyed by
conversation UUID. It is separate from observation and discovery history;
deleting a conversation never changes infrastructure records. Keep the
database and backups private because conversation text can contain
operator-provided sensitive information even after common credential
patterns are redacted.


An additive `conversation_actions` table stores sanitized proposals and
execution audit. The existing schema version and previously persisted
messages remain compatible. Old messages have optional dialogue and
reference fields. The conversation message pair and its new proposals
commit together. SQLite also serializes approval and rejection so the
same proposal cannot start twice. Renaming a conversation updates its
title and current history within one transaction. Independent accepted
turns append to the most recently committed history.

Each conversation keeps up to 80 terminal actions and up to ten pending
proposals, plus any approved or running actions. Expiration is evaluated
on access. Deleting a conversation cancels its proposals and leaves the
bounded audit available by conversation ID. The service records discovered
run IDs when available. On startup, interrupted approved or running actions
are marked failed and require operator review. The single-writer design
applies to execution and startup recovery as well as inventory.
