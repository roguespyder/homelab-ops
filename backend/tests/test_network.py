import pytest

from app.discovery.providers.linux import address, identifier, ip_id
from app.domain.assets import IdentifierType
from app.domain.observations import AssetObservation
from app.inventory.network import project
from app.persistence.sqlite import SQLiteStore


def sighting(ip="fe80::1", hardware="02:00:00:00:00:01", dev="test0", provider="neighbors"):
    ids = [ip_id(address(ip), dev)]
    if hardware:
        ids.append(identifier(IdentifierType.MAC_ADDRESS, hardware, dev))
    return AssetObservation(
        provider_id=provider,
        provider_instance_id="local",
        identifiers=ids,
        attributes={"states": ["STALE"]},
    )


@pytest.mark.asyncio
async def test_replay(tmp_path):
    path = tmp_path / "history.db"
    db = SQLiteStore(path)
    events = [
        sighting(),
        sighting(),
        sighting("192.0.2.1"),
        sighting(dev="test1"),
        sighting(provider="routes"),
    ]
    await db.transact(lambda r: [r.append(e) for e in events])
    await db.close()
    db = SQLiteStore(path)
    devices = await db.transact(project)
    assert len(devices) == 2
    device = next(d for d in devices if d.scope == "local/test0")
    assert device.history == events[2::-1]
    assert device.identity == "provisional"
    assert device.addresses == {"fe80::1", "192.0.2.1"}
    await db.transact(lambda r: r.append(sighting(hardware="02:00:00:00:00:02")))
    assert sorted(d.identity for d in await db.transact(project)) == [
        "ambiguous",
        "ambiguous",
        "provisional",
    ]
    assert await db.transact(lambda r: r.assets()) == []
    await db.close()


@pytest.mark.asyncio
async def test_missing_link_is_separate():
    db = SQLiteStore()
    await db.transact(
        lambda r: [r.append(sighting(hardware=None)), r.append(sighting(provider="interfaces"))]
    )
    devices = await db.transact(project)
    assert len(devices) == 2 and all(d.ambiguous for d in devices)
    await db.close()


@pytest.mark.asyncio
async def test_names(tmp_path):
    from app.core.config import Settings
    from app.inventory.names import load_names, names

    hosts = tmp_path / "hosts"
    hosts.write_text("192.0.2.1 A.test. <unsafe> # comment\nfe80::1 wrong\n")
    mappings = tmp_path / "names"
    mappings.write_text("local/test0 192.0.2.1 b.test\nlocal/test1 192.0.2.1 other\n")
    settings = Settings(_env_file=None, hosts_file=hosts, hostname_mappings=mappings)
    records = load_names(settings)
    db = SQLiteStore()
    event = sighting("192.0.2.1")
    event.identifiers.append(identifier(IdentifierType.HOSTNAME, "C.test", "test0"))
    await db.transact(lambda r: r.append(event))
    device = (await db.transact(project))[0]
    result = names(device, records)
    assert [(n.value, n.source) for n in result] == [
        ("c.test", "neighbors"),
        ("a.test", "hosts"),
        ("b.test", "operator"),
    ]
    assert result[0].observation == event.id
    assert result[-1].confidence > result[1].confidence
    assert "fe80::1" not in records
    settings.demo_enabled = True
    assert load_names(settings) == {}
    await db.close()


def test_allocations(tmp_path):
    from app.core.config import Settings
    from app.inventory.vendors import allocations, vendor

    path = tmp_path / "ieee.csv"
    path.write_text("""Registry,Assignment,Organization Name
MA-L,001122,Large
MA-M,001122A,Medium
MA-S,001122abc,"Small, Inc"
MA-L,021122,Local
MA-L,011122,Group
MA-L,000000,Zero
MA-L,001133,One
MA-L,001133,Two
""")
    settings = Settings(_env_file=None, ieee_file=path)
    table = allocations(settings)
    assert vendor("00:11:22:AB:c0:11", table) == "Small, Inc"
    assert vendor("00:11:22:aa:00:00", table) == "Medium"
    assert vendor("00:11:22:bb:00:00", table) == "Large"
    for value in [
        None,
        "bad",
        "02:11:22:ab:c0:11",
        "01:11:22:00:00:00",
        "00:00:00:00:00:00",
        "00:11:33:00:00:00",
    ]:
        assert vendor(value, table) is None
    settings.demo_enabled = True
    assert allocations(settings) == {}
    assert allocations(Settings(_env_file=None)) == {}


@pytest.mark.asyncio
async def test_only_persisted_associations_verify():
    from app.domain.assets import Asset

    db = SQLiteStore()
    for index in range(2):
        asset = Asset(name=f"fixture-{index}")
        event = sighting()
        event.asset_id = asset.id
        await db.transact(lambda repo: (repo.save(asset), repo.append(event)))
        device = (await db.transact(project))[0]
        if index == 0:
            assert device.identity == "verified" and device.asset_id == asset.id
        else:
            assert device.identity == "ambiguous" and device.asset_id is None
    await db.close()
