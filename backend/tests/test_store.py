import asyncio
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
import pytest_asyncio

from app.domain.assets import Asset, AssetIdentifier
from app.persistence.sqlite import SQLiteStore
from tests.simulated_provider import SimulatedProvider, make_context

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(params=[False, True])
async def store(request, tmp_path):
    db = SQLiteStore(tmp_path / "test.db" if request.param else None)
    try:
        yield db
    finally:
        await db.close()


async def test_inventory(store):
    identity = AssetIdentifier(identifier_type="hostname", value="demo", scope="lab")
    a = Asset(name="Demo", identifiers=[identity], asset_type="router", attributes={"a": [1, None]})
    b = Asset(name="other", status="online")

    def check(repo):
        assert repo.asset(a.id) is None
        repo.save(a)
        repo.save(b)
        assert repo.asset(a.id) == a
        assert repo.matching(identity) == [a]
        assert not repo.matching(identity.model_copy(update={"scope": None}))
        assert repo.assets(search="dem", kind=a.asset_type) == [a]
        assert repo.assets(status=b.status) == [b]
        assert not repo.assets(search="%")
        assert repo.assets(limit=1, offset=1) == [max([a, b], key=lambda x: x.id)]
        assert repo.summary() == {"online": 1, "unknown": 1}
        a.identifiers.clear()
        repo.save(a)
        assert not repo.matching(identity)
        assert repo.asset(a.id) == a

    await store.transact(check)


async def test_history(store):
    provider = SimulatedProvider("mock")
    first, second = [await provider.discover(make_context(provider)) for _ in range(2)]
    second.started_at = first.started_at
    a = Asset(name="asset")
    obs = first.observations[0].model_copy(update={"asset_id": a.id})

    def write(repo):
        repo.save(a)
        repo.record(first)
        repo.record(second)
        repo.append(obs)
        repo.append(second.observations[0])

    await store.transact(write)

    def read(repo):
        assert repo.observation(obs.id) == obs
        assert repo.observations(a.id) == [obs]
        assert len(repo.observations(offset=1)) == 1
        assert repo.result(first.discovery_run_id) == first
        assert repo.results("simulated") == sorted(
            [first, second], key=lambda x: x.discovery_run_id
        )
        assert not repo.results("missing")

    await store.transact(read)
    for duplicate in [lambda r: r.append(obs), lambda r: r.record(first)]:
        with pytest.raises(sqlite3.IntegrityError):
            await store.transact(duplicate)
    await store.transact(read)


async def test_conversation_records_persist_and_delete(store):
    key = uuid4()
    await store.transact(
        lambda repo: repo.save_conversation(
            key,
            "Operations",
            '[{"role":"user","content":"status"}]',
            "2026-01-01T00:00:00+00:00",
        )
    )
    row = await store.transact(lambda repo: repo.conversation(key))
    assert row["title"] == "Operations"
    assert row["messages"] == [{"role": "user", "content": "status"}]
    assert await store.transact(lambda repo: repo.conversations()) == [
        {
            "id": key,
            "title": "Operations",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    ]
    await store.transact(lambda repo: repo.delete_conversation(key))
    assert await store.transact(lambda repo: repo.conversation(key)) is None


async def test_rollback(store):
    a = Asset(name="new")

    def fail(repo):
        repo.save(a)
        repo.assets(limit=101)

    with pytest.raises(ValueError):
        await store.transact(fail)
    assert await store.transact(lambda r: r.assets()) == []
    with pytest.raises(ValueError):
        await store.transact(lambda r: r.save(a.model_copy(update={"name": ""})))


async def test_close(store):
    await store.transact(lambda r: r.assets())
    await store.close()
    with pytest.raises(RuntimeError):
        await store.transact(lambda r: r.assets())


async def test_reopen_and_concurrent_updates(tmp_path):
    path = tmp_path / "store"
    a = Asset(name="item")
    stores = [SQLiteStore(path), SQLiteStore(path)]

    def increment(repo):
        current = repo.asset(a.id) or a
        current.tags.append("updated")
        repo.save(current)

    try:
        await asyncio.gather(*(stores[i % 2].transact(increment) for i in range(20)))
    finally:
        for db in stores:
            await db.close()
    db = SQLiteStore(path)
    try:
        assert len((await db.transact(lambda r: r.asset(a.id))).tags) == 20
    finally:
        await db.close()


@pytest.mark.parametrize("corrupt", ["PRAGMA user_version=2", "UPDATE assets SET data='{}'"])
async def test_corruption(tmp_path, corrupt):
    path = tmp_path / "db"
    db = SQLiteStore(path)
    await db.transact(lambda r: r.save(Asset(name=str(uuid4()))))
    await db.close()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(corrupt)
    db = SQLiteStore(path)
    try:
        with pytest.raises(ValueError):
            await db.transact(lambda r: r.assets())
    finally:
        await db.close()


async def test_global_asset_sort(store):
    def check(repo):
        rows = [Asset(name=f"worker-{i}") for i in range(120)]
        for row in reversed(rows):
            repo.save(row)
        assert repo.assets(sort="name", search="worker", limit=10, offset=90) == rows[90:100]
        for desc in [False, True]:
            assert repo.assets(
                sort="health", assessments={str(rows[3].id): "healthy"}, descending=desc, limit=1
            ) == [rows[3]]

    await store.transact(check)
