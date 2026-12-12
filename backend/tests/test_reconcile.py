import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
import pytest_asyncio

from app.domain.assets import AssetIdentifier
from app.domain.observations import AssetObservation
from app.inventory.reconcile import Conflict, ingest, reconcile
from app.persistence.sqlite import SQLiteStore

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    store = SQLiteStore()
    try:
        yield store
    finally:
        await store.close()


def identifier(kind="provider_id", value="example", scope=None):
    return AssetIdentifier(identifier_type=kind, value=value, scope=scope)


def sample(*ids, provider="sim", instance="a", **kwargs):
    return AssetObservation(
        provider_id=provider,
        provider_instance_id=instance,
        identifiers=list(ids) or [identifier()],
        **kwargs,
    )


async def test_replay(db):
    obs = sample()
    first = await ingest(db, obs)
    repeat = await ingest(db, obs)
    assert repeat.repeated and repeat.asset_id == first.asset_id
    obs.name = "changed"
    assert (await ingest(db, obs)).conflict == Conflict.REPLAY
    history = await db.transact(lambda r: r.observations())
    assert len(history) == 1 and history[0].name is None
    assert obs.asset_id is None


async def test_correlation(db):
    uid = identifier("system_uuid", str(uuid4()))
    a = await ingest(db, sample(uid, identifier()))
    b = await ingest(db, sample(identifier("system_uuid", uid.value.upper()), provider="other"))
    assert a.asset_id and a == b
    assert (await ingest(db, sample())) == a
    assert (await ingest(db, sample(instance="b"))) != a
    assert (await ingest(db, sample(provider="other"))) != a
    assert {o.provider_id for o in await db.transact(lambda r: r.observations(a.asset_id))} == {
        "sim",
        "other",
    }


@pytest.mark.parametrize(
    "kind", ["ipv4", "hostname", "mac_address", "serial_number", "system_uuid"]
)
async def test_weak_collision(db, kind):
    weak = identifier(kind)
    a = await ingest(db, sample(weak, identifier()))
    b = await ingest(db, sample(weak, identifier(), instance="b"))
    assert a.asset_id != b.asset_id
    obs = sample(weak)
    assert (await ingest(db, obs)).conflict == Conflict.WEAK
    assert await db.transact(lambda r: r.observation(obs.id)) == obs
    assert len(await db.transact(lambda r: r.assets())) == 2


async def test_network_scope(db):
    left, right = [identifier("mac_address", scope=s) for s in ("left", "right")]
    a = await ingest(db, sample(left, identifier()))
    await ingest(db, sample(right, identifier(), instance="b"))
    assert [x.id for x in await db.transact(lambda r: r.matching(left))] == [a.asset_id]


async def test_conflicts(db):
    s = identifier("serial_number", "one", "maker")
    t = identifier("serial_number", "two", "maker")
    await ingest(db, sample(s, identifier(), asset_type="router"))
    assert (await ingest(db, sample(t, identifier()))).conflict == Conflict.CONTRADICTION
    await ingest(db, sample(t))
    assert (await ingest(db, sample(t, identifier()))).conflict == Conflict.AMBIGUOUS
    assert (await ingest(db, sample(s, asset_type="camera"))).conflict == Conflict.TYPE
    assert (await ingest(db, sample(s, asset_id=uuid4()))).conflict == Conflict.CLAIM
    assert len(await db.transact(lambda r: r.assets())) == 2


async def test_precedence(db):
    current = sample(name="current", confidence=0.9, attributes={"key": 1})
    old = sample(
        name="old",
        model="demo",
        confidence=0.9,
        observed_at=current.observed_at - timedelta(days=1),
    )
    weak = sample(name="weak", confidence=0.1, attributes={"key": 2})
    for obs in [current, weak, old]:
        result = await ingest(db, obs)
    a = await db.transact(lambda r: r.asset(result.asset_id))
    assert (a.name, a.model, a.attributes) == ("current", "demo", {"key": 1})
    assert (a.first_seen, a.last_seen) == (old.observed_at, weak.observed_at)


async def test_rollback(db):
    def fail(repo):
        reconcile(repo, sample())
        raise RuntimeError

    with pytest.raises(RuntimeError):
        await db.transact(fail)
    assert not await db.transact(lambda r: r.assets() or r.observations())


async def test_race(tmp_path):
    stores = [SQLiteStore(tmp_path / "db") for _ in range(2)]
    try:
        results = await asyncio.gather(*(ingest(stores[i % 2], sample()) for i in range(12)))
        assert len({r.asset_id for r in results}) == 1
        assert len(await stores[0].transact(lambda r: r.observations(results[0].asset_id))) == 12
    finally:
        for store in stores:
            await store.close()


async def test_unresolved_replay(db):
    obs = sample(identifier("hostname"))
    await ingest(db, obs)
    retry = await ingest(db, obs)
    assert retry.repeated and retry.conflict == Conflict.UNRESOLVED
    assert await db.transact(lambda r: r.observations()) == [obs]
