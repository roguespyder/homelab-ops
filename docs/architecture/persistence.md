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
UTC sort keys order history newest first with UUID ties. Asset pages use
UUID order and literal name substrings (ASCII case folding), limit 1–100.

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
Offline hints load separately on restart. Schema v1 is unchanged.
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
