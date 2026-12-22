import asyncio
import json
import sqlite3
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.discovery.execution import DiscoveryResult
from app.domain.assets import Asset, AssetIdentifier, AssetStatus, AssetType
from app.domain.base import DomainModel
from app.domain.observations import AssetObservation
from app.ordering import natural
from app.persistence.contracts import Repositories, Sort

_SCHEMA = (
    "CREATE TABLE assets(id TEXT PRIMARY KEY NOT NULL, data TEXT NOT NULL)",
    """CREATE TABLE identities(kind TEXT, value TEXT, scope TEXT,
       asset TEXT REFERENCES assets(id), PRIMARY KEY(kind,value,scope,asset)) WITHOUT ROWID""",
    """CREATE TABLE observations(id TEXT PRIMARY KEY NOT NULL, asset TEXT REFERENCES assets(id),
       stamp TEXT NOT NULL, data TEXT NOT NULL)""",
    "CREATE INDEX history ON observations(asset, stamp DESC,id)",
    """CREATE TABLE runs(id TEXT PRIMARY KEY NOT NULL, provider TEXT NOT NULL,
       stamp TEXT NOT NULL, data TEXT NOT NULL)""",
    "CREATE INDEX chronology ON runs(stamp DESC,id)",
    "PRAGMA user_version=1",
)


def _stamp(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="microseconds")


def _page(limit: int, offset: int) -> tuple[int, int]:
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Invalid page")
    return limit, offset


def _encode(model: type[DomainModel], value: DomainModel) -> str:
    validated = model.model_validate(value.model_dump(warnings="error"))
    return json.dumps(validated.model_dump(mode="json"), allow_nan=False)


def _decode[T: DomainModel](model: type[T], row: tuple[str, str]) -> T:
    key, data = row
    value = model.model_validate_json(data)
    missing = set(model.model_fields) - value.model_fields_set
    if model is DiscoveryResult:
        missing.discard("reconciliation")  # Pre-count run records
    if missing:
        raise ValueError("Incomplete record")
    if str(value.discovery_run_id if isinstance(value, DiscoveryResult) else value.id) != key:
        raise ValueError("Stored identity mismatch")
    return value


class _Session:
    def __init__(self, db: sqlite3.Connection, cache: dict):
        self.db = db
        self.cache = cache

    def cached[T](self, build: Callable[[Repositories], T]) -> T:
        revision = (self.db.total_changes, self.db.execute("PRAGMA data_version").fetchone()[0])
        if self.cache.get("revision") != revision:
            self.cache.clear()
            self.cache["revision"] = revision
        if build not in self.cache:
            self.cache[build] = build(self)
        return self.cache[build]

    def dashboard_services(self) -> list[dict]:
        return [
            json.loads(data)
            for (data,) in self.db.execute(
                "SELECT data FROM dashboard_services ORDER BY updated_at,id"
            )
        ]

    def save_dashboard_service(self, key: str, data: str) -> None:
        self.db.execute(
            """INSERT INTO dashboard_services VALUES(?,?,?) ON CONFLICT(id)
            DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at""",
            (key, data, _stamp(datetime.now(UTC))),
        )

    def delete_dashboard_service(self, key: str) -> None:
        self.db.execute("DELETE FROM dashboard_services WHERE id=?", (key,))

    def network_discovery_state(self) -> str | None:
        row = self.db.execute("SELECT data FROM network_discovery_state WHERE id=1").fetchone()
        return row[0] if row else None

    def save_network_discovery_state(self, data: str) -> None:
        self.db.execute(
            "INSERT INTO network_discovery_state VALUES(1,?) ON CONFLICT(id) "
            "DO UPDATE SET data=excluded.data",
            (data,),
        )

    def inventory(self) -> Iterator[tuple[Asset, str | None]]:
        # One indexed history lookup per asset. Never expose arbitrary attributes.
        rows = self.db.execute("""SELECT a.id,a.data,
            (SELECT json_extract(o.data,'$.provider_id') FROM observations o
             WHERE o.asset=a.id ORDER BY o.stamp DESC,o.id LIMIT 1)
            FROM assets a ORDER BY a.id""")
        for key, data, provider in rows:
            yield _decode(Asset, (key, data)), provider

    def display_names(self) -> dict[str, tuple[str | None, int]]:
        return {
            key: (name, revision)
            for key, name, revision in self.db.execute(
                "SELECT subject,name,revision FROM display_names"
            )
        }

    def set_display_name(self, key: str, value: str | None, revision: int) -> None:
        # The caller compares the revision under BEGIN IMMEDIATE. Retain the
        # counter on reset so a stale editor cannot overwrite a later change.
        self.db.execute(
            """INSERT INTO display_names VALUES(?,?,?)
            ON CONFLICT(subject) DO UPDATE SET name=excluded.name, revision=excluded.revision""",
            (key, value, revision + 1),
        )

    def save(self, asset: Asset) -> None:
        key = str(asset.id)
        self.db.execute(
            """INSERT INTO assets VALUES(?,?)
            ON CONFLICT(id) DO UPDATE SET data=excluded.data""",
            (key, _encode(Asset, asset)),
        )
        self.db.execute("DELETE FROM identities WHERE asset=?", (key,))
        self.db.executemany(
            "INSERT INTO identities VALUES(?,?,?,?)",
            [(i.identifier_type, i.value, i.scope or "", key) for i in asset.identifiers],
        )

    def asset(self, key: UUID) -> Asset | None:
        row = self.db.execute("SELECT id,data FROM assets WHERE id=?", (str(key),)).fetchone()
        return _decode(Asset, row) if row else None

    def matching(self, identifier: AssetIdentifier) -> list[Asset]:
        rows = self.db.execute(
            """SELECT id,data FROM assets JOIN identities ON asset=id
          WHERE kind=? AND value=? AND scope=? ORDER BY id""",
            (identifier.identifier_type, identifier.value, identifier.scope or ""),
        )
        return [_decode(Asset, row) for row in rows]

    _filters = """ FROM assets
          WHERE (? IS NULL OR json_extract(data,'$.asset_type')=?)
          AND (? IS NULL OR json_extract(data,'$.status')=?)
          AND (?='' OR instr(lower(json_extract(data,'$.name')),lower(?))>0)"""

    def asset_count(self, kind: AssetType | None, status: AssetStatus | None, search: str) -> int:
        return self.db.execute(
            "SELECT count(*)" + self._filters, (kind, kind, status, status, search, search)
        ).fetchone()[0]

    def type_counts(self) -> dict[AssetType, int]:
        rows = self.db.execute(
            "SELECT json_extract(data,'$.asset_type'),count(*) FROM assets GROUP BY 1"
        )
        return {AssetType(kind): count for kind, count in rows}

    def assets(
        self,
        *,
        kind: AssetType | None = None,
        status: AssetStatus | None = None,
        search: str = "",
        sort: Sort = "id",
        assessments: dict[str, str] | None = None,
        descending: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Asset]:
        def compare(a, b):
            left, right = natural(a), natural(b)
            return (left > right) - (left < right)

        self.db.create_collation("natural_name", compare)
        self.db.create_function("snapshot_health", 1, (assessments or {}).get)
        self.db.create_function("utc_stamp", 1, lambda value: _stamp(datetime.fromisoformat(value)))
        column = {
            "health": "snapshot_health(id) IS NULL, snapshot_health(id)",
            "last_seen": "utc_stamp(json_extract(data,'$.last_seen'))",
            "id": "id",
            "name": "json_extract(data,'$.name') COLLATE natural_name",
            "type": "json_extract(data,'$.asset_type')",
            "status": "json_extract(data,'$.status')",
        }[sort]
        direction = "DESC" if descending else "ASC"
        rows = self.db.execute(
            "SELECT id,data"
            + self._filters
            + f" ORDER BY {column} {direction}, id LIMIT ? OFFSET ?",
            (kind, kind, status, status, search, search, *_page(limit, offset)),
        )
        return [_decode(Asset, row) for row in rows]

    def summary(self) -> dict[AssetStatus, int]:
        rows = self.db.execute(
            "SELECT json_extract(data,'$.status'),count(*) FROM assets GROUP BY 1"
        )
        return {AssetStatus(status): count for status, count in rows}

    def append(self, observation: AssetObservation) -> None:
        self.db.execute(
            "INSERT INTO observations VALUES(?,?,?,?)",
            (
                str(observation.id),
                str(observation.asset_id) if observation.asset_id else None,
                _stamp(observation.observed_at),
                _encode(AssetObservation, observation),
            ),
        )

    def observation(self, key: UUID) -> AssetObservation | None:
        row = self.db.execute("SELECT id,data FROM observations WHERE id=?", (str(key),)).fetchone()
        return _decode(AssetObservation, row) if row else None

    def compute_history(self, *, network_only: bool = False) -> Iterator[AssetObservation]:
        rows = self.db.execute(
            """SELECT id,data FROM observations
            WHERE json_extract(data,'$.provider_id')='kubernetes'
              AND (?=0 OR json_extract(data,'$.asset_type') IN ('cluster','compute_node')
                   OR json_extract(data,'$.attributes.kind') IN ('Service','Ingress'))
            ORDER BY stamp DESC,id""",
            (network_only,),
        )
        for row in rows:
            yield _decode(AssetObservation, row)

    def snapshot_heads(self) -> dict[tuple[str, str], UUID]:
        """Include empty reads so withdrawn routes and neighbors stay historical."""
        heads = {}
        for provider, instance, key in self.db.execute("""
            SELECT provider,json_extract(data,'$.provider_instance_id'),id FROM runs
            WHERE provider IN ('interfaces','neighbors','routes','kubernetes')
              AND json_extract(data,'$.status') IN ('success','partial')
            ORDER BY stamp DESC,id"""):
            heads.setdefault((provider, instance), UUID(key))
        return heads

    def network_history(self) -> Iterator[AssetObservation]:
        rows = self.db.execute("""SELECT id,data FROM observations
            WHERE json_extract(data,'$.provider_id') IN ('interfaces','neighbors','routes')
            ORDER BY stamp DESC,id""")
        for row in rows:
            yield _decode(AssetObservation, row)

    def observations(
        self, asset_id: UUID | None = None, *, limit: int = 50, offset: int = 0
    ) -> list[AssetObservation]:
        """Keep per-asset reads on the history index when assessing a page of assets."""
        # The optional filter is fixed SQL. Bind every caller-supplied value.
        where = " WHERE asset=?" if asset_id else ""
        params = (str(asset_id),) if asset_id else ()
        rows = self.db.execute(
            "SELECT id,data FROM observations" + where + " ORDER BY stamp DESC,id LIMIT ? OFFSET ?",
            (*params, *_page(limit, offset)),
        )
        return [_decode(AssetObservation, row) for row in rows]

    def record(self, result: DiscoveryResult) -> None:
        self.db.execute(
            "INSERT INTO runs VALUES(?,?,?,?)",
            (
                str(result.discovery_run_id),
                result.provider_id,
                _stamp(result.started_at),
                _encode(DiscoveryResult, result),
            ),
        )

    def result(self, key: UUID) -> DiscoveryResult | None:
        row = self.db.execute("SELECT id,data FROM runs WHERE id=?", (str(key),)).fetchone()
        return _decode(DiscoveryResult, row) if row else None

    def run_summaries(self, provider: str | None) -> Iterator[dict]:
        rows = self.db.execute(
            """SELECT json_set(json_remove(data,'$.observations','$.errors'),
        '$.observation_count',json_array_length(data,'$.observations'),
        '$.error_count',json_array_length(data,'$.errors'))
        FROM runs WHERE ? IS NULL OR provider=?""",
            (provider, provider),
        )
        for (data,) in rows:
            yield json.loads(data)

    def results(
        self, provider: str | None = None, *, limit: int = 50, offset: int = 0
    ) -> list[DiscoveryResult]:
        rows = self.db.execute(
            """SELECT id,data FROM runs WHERE ? IS NULL OR provider=?
          ORDER BY stamp DESC,id LIMIT ? OFFSET ?""",
            (provider, provider, *_page(limit, offset)),
        )
        return [_decode(DiscoveryResult, row) for row in rows]

    def recent_runs(self, limit: int, *, run: UUID | None = None) -> list[dict]:
        where = "WHERE r.id=?" if run else ""
        params = (str(run),) if run else ()
        rows = self.db.execute(
            """SELECT r.id, r.provider,
            json_extract(r.data,'$.provider_instance_id'), json_extract(r.data,'$.completed_at'),
            json_extract(r.data,'$.status'), json_extract(r.data,'$.reconciliation'),
            json_array_length(r.data,'$.observations'), json_array_length(r.data,'$.errors')
            FROM runs AS r """
            + where
            + " ORDER BY r.stamp DESC,r.id LIMIT ?",
            (*params, _page(limit, 0)[0]),
        )
        results = [
            dict(
                discovery_run_id=UUID(i),
                provider_id=p,
                provider_instance_id=k,
                completed_at=datetime.fromisoformat(t),
                status=s,
                reconciliation=json.loads(r) if r else None,
                observation_count=o,
                error_count=e,
                superseded=False,
            )
            for i, p, k, t, s, r, o, e in rows
        ]
        if run and results:
            results[0]["superseded"] = bool(
                self.db.execute(
                    """SELECT 1 FROM runs AS newer JOIN runs AS target ON target.id=?
                WHERE newer.provider=target.provider
                AND json_extract(newer.data,'$.provider_instance_id') =
                    json_extract(target.data,'$.provider_instance_id')
                AND (newer.stamp > target.stamp OR
                    (newer.stamp = target.stamp AND newer.id < target.id))
                LIMIT 1""",
                    (str(run),),
                ).fetchone()
            )
        return results

    def run_observation_preview(self, run: UUID) -> list[tuple[str, str, str]]:
        """Read a small typed projection without decoding a full run or its error payload."""
        return list(
            self.db.execute(
                """SELECT json_extract(o.value,'$.id'), json_extract(o.value,'$.asset_type'),
            json_extract(o.value,'$.status')
            FROM runs JOIN json_each(runs.data,'$.observations') AS o
            WHERE runs.id=? LIMIT 2""",
                (str(run),),
            )
        )

    def ai_configuration(self) -> str | None:
        row = self.db.execute("SELECT data FROM ai_configuration WHERE id=1").fetchone()
        return row[0] if row else None

    def set_ai_configuration(self, data: str | None) -> None:
        if data is None:
            self.db.execute("DELETE FROM ai_configuration WHERE id=1")
        else:
            self.db.execute(
                "INSERT INTO ai_configuration VALUES(1,?) ON CONFLICT(id) "
                "DO UPDATE SET data=excluded.data",
                (data,),
            )

    def conversations(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC,id"
        )
        return [dict(id=UUID(i), title=t, created_at=c, updated_at=u) for i, t, c, u in rows]

    def conversation(self, key: UUID) -> dict | None:
        row = self.db.execute(
            "SELECT id,title,created_at,updated_at,messages FROM conversations WHERE id=?",
            (str(key),),
        ).fetchone()
        if not row:
            return None
        return dict(
            id=UUID(row[0]),
            title=row[1],
            created_at=row[2],
            updated_at=row[3],
            messages=json.loads(row[4]),
        )

    def save_conversation(self, key: UUID, title: str, messages: str, stamp: str) -> None:
        self.db.execute(
            """INSERT INTO conversations(id,title,created_at,updated_at,messages) VALUES(?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET title=excluded.title,
            updated_at=excluded.updated_at,messages=excluded.messages""",
            (str(key), title, stamp, stamp, messages),
        )

    def actions(self, conversation: UUID) -> list[dict]:
        return [
            json.loads(data)
            for (data,) in self.db.execute(
                "SELECT data FROM conversation_actions WHERE conversation=? "
                "ORDER BY stamp DESC,id LIMIT 100",
                (str(conversation),),
            )
        ]

    def action(self, conversation: UUID, key: UUID) -> dict | None:
        row = self.db.execute(
            "SELECT data FROM conversation_actions WHERE conversation=? AND id=?",
            (str(conversation), str(key)),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def active_actions(self) -> list[dict]:
        return [
            json.loads(data)
            for (data,) in self.db.execute(
                "SELECT data FROM conversation_actions WHERE status IN ('approved','running')"
            )
        ]

    def save_action(
        self, conversation: UUID, key: UUID, status: str, stamp: str, data: str
    ) -> None:
        self.db.execute(
            """INSERT INTO conversation_actions VALUES(?,?,?,?,?) ON CONFLICT(id)
            DO UPDATE SET status=excluded.status,data=excluded.data""",
            (str(key), str(conversation), status, stamp, data),
        )
        # Pending and in-flight actions keep their records until they reach a terminal state.
        self.db.execute(
            """DELETE FROM conversation_actions WHERE id IN (
            SELECT id FROM conversation_actions WHERE conversation=?
            AND status NOT IN ('proposed','approved','running')
            ORDER BY stamp DESC,id LIMIT -1 OFFSET 80
        )""",
            (str(conversation),),
        )

    def delete_conversation(self, key: UUID) -> None:
        self.db.execute("DELETE FROM conversations WHERE id=?", (str(key),))


# SQLite header marker prevents accidental reuse in either direction.
_DEMO_ID = 0x5253444D


class SQLiteStore:
    def __init__(self, path: Path | None = None, *, demo: bool = False):
        self._demo = demo
        self._path = path
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._db: sqlite3.Connection | None = None
        self._closed = False
        self._cache = {}

    def _run[T](self, operation: Callable[[Repositories], T]) -> T:
        new_demo = False
        if self._db is None:
            if self._demo:
                if self._path is None:
                    new_demo = True
                else:
                    if self._path.is_symlink() or str(self._path) == ":memory:":
                        raise ValueError("Invalid demonstration path")
                    try:
                        self._path.touch(mode=0o600, exist_ok=False)
                        new_demo = True
                    except FileExistsError:
                        if not self._path.is_file():
                            raise ValueError("Invalid demonstration path") from None
            self._db = sqlite3.connect(self._path or ":memory:")
            self._db.execute("PRAGMA foreign_keys=ON")
        with self._db as db:
            db.execute("BEGIN IMMEDIATE")
            before = db.total_changes
            version = db.execute("PRAGMA user_version").fetchone()[0]
            marker = db.execute("PRAGMA application_id").fetchone()[0]
            if self._demo and new_demo and not version and not marker:
                if db.execute("SELECT 1 FROM sqlite_schema").fetchone():
                    raise ValueError("Expected empty demonstration storage")
                db.execute(f"PRAGMA application_id={_DEMO_ID}")
            elif marker != (_DEMO_ID if self._demo else 0):
                raise ValueError("Inventory storage mode mismatch")
            if version == 0:
                for statement in _SCHEMA:
                    db.execute(statement)
            elif version != 1:
                raise ValueError("Unsupported inventory schema")
            # Additive v1 extension. Old binaries ignore this table and no
            # asset, identity, observation or simulation marker is rewritten.
            db.execute("""CREATE TABLE IF NOT EXISTS display_names(
                subject TEXT PRIMARY KEY NOT NULL, name TEXT,
                revision INTEGER NOT NULL CHECK(revision > 0)) WITHOUT ROWID""")
            db.execute("""CREATE TABLE IF NOT EXISTS ai_configuration(
                id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS conversations(
                id TEXT PRIMARY KEY NOT NULL, title TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, messages TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS conversation_actions(
                id TEXT PRIMARY KEY NOT NULL, conversation TEXT NOT NULL, status TEXT NOT NULL,
                stamp TEXT NOT NULL, data TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS dashboard_services(
                id TEXT PRIMARY KEY NOT NULL, data TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS network_discovery_state(
                id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)""")
            db.execute("""CREATE INDEX IF NOT EXISTS conversation_action_history
                ON conversation_actions(conversation,stamp DESC,id)""")
            db.execute("""CREATE INDEX IF NOT EXISTS conversation_action_state
                ON conversation_actions(status)""")
            try:
                return operation(_Session(db, self._cache))
            finally:
                if db.total_changes != before:
                    self._cache.clear()

    async def transact[T](self, operation: Callable[[Repositories], T]) -> T:
        if self._closed:
            raise RuntimeError("Store closed")
        return await asyncio.get_running_loop().run_in_executor(self._worker, self._run, operation)

    def _disconnect(self) -> None:
        if self._db is not None:
            self._db.close()

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            try:
                await asyncio.shield(
                    asyncio.get_running_loop().run_in_executor(self._worker, self._disconnect)
                )
            finally:
                await asyncio.to_thread(self._worker.shutdown)
