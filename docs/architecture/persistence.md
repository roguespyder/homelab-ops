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
