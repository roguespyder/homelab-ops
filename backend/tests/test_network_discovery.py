import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.network_discovery import Network, NetworkDiscovery
from app.persistence.sqlite import SQLiteStore


class Store:
    def __init__(self):
        self.data = None

    async def transact(self, operation):
        class Repo:
            def network_discovery_state(inner):
                return self.data

            def save_network_discovery_state(inner, data):
                self.data = data

        return operation(Repo())


def test_cidr_normalization_and_target_restrictions():
    assert Network(name="Home", cidr="192.168.2.8/24").cidr == "192.168.2.0/24"
    for cidr in ("8.8.8.0/24", "127.0.0.0/24", "169.254.1.0/24", "10.0.0.0/16", "224.0.0.0/24"):
        with pytest.raises(ValueError):
            Network(name="bad", cidr=cidr)


@pytest.mark.asyncio
async def test_scan_lifecycle_reachability_and_acknowledgment():
    service = NetworkDiscovery(Store(), False, ("192.168.2.0/24",))
    network = await service.add(Network(name="Home", cidr="192.168.2.0/30", enabled=True))

    async def active(_):
        return {"192.168.2.1"}, {}, {"192.168.2.1", "192.168.2.2"}, set()

    run = await service.scan(network.id, active)
    assert run.status == "success"
    first = service.devices["ip:" + str(network.id) + ":192.168.2.1"]
    assert first.reachability == "reachable" and not first.new
    assert len(service.devices) == 1

    async def down(_):
        return set(), {}, {"192.168.2.1", "192.168.2.2"}, set()

    await service.scan(network.id, down)
    assert first.reachability == "unreachable"

    async def arrival(_):
        return {"192.168.2.2"}, {}, {"192.168.2.1", "192.168.2.2"}, set()

    await service.scan(network.id, arrival)
    arriving = service.devices["ip:" + str(network.id) + ":192.168.2.2"]
    assert arriving.new
    await service.acknowledge(arriving.id)
    assert arriving.acknowledged and not arriving.new
    await service.acknowledge(first.id)
    assert first.acknowledged and not first.new
    reloaded = NetworkDiscovery(service.store, False, ("192.168.2.0/24",))
    await reloaded.load()
    assert reloaded.devices[arriving.id].acknowledged
    assert reloaded.devices[first.id].reachability == "unreachable"


@pytest.mark.asyncio
async def test_arp_is_supplemental_and_absence_becomes_unknown():
    service = NetworkDiscovery(Store(), False, ("192.168.2.0/24",))
    network = await service.add(Network(name="Home", cidr="192.168.2.0/30", enabled=True))

    async def evidence(_):
        return set(), {"192.168.2.1": "aa:bb:cc:dd:ee:ff"}, set(), set()

    await service.scan(network.id, evidence)
    device = next(iter(service.devices.values()))
    assert device.reachability == "unknown"


@pytest.mark.asyncio
async def test_duplicate_scan_and_cancellation_are_recorded():
    service = NetworkDiscovery(Store(), False, ("192.168.2.0/24",))
    network = await service.add(Network(name="Home", cidr="192.168.2.0/30", enabled=True))
    gate = asyncio.Event()

    async def waiting(_):
        await gate.wait()
        return set(), {}, set(), set()

    task = asyncio.create_task(service.scan(network.id, waiting))
    await asyncio.sleep(0)
    with pytest.raises(RuntimeError):
        await service.scan(network.id)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service.scans[-1].status == "cancelled"


@pytest.mark.asyncio
async def test_demo_mode_never_calls_discovery():
    service = NetworkDiscovery(Store(), True)
    network = await service.add(Network(name="Home", cidr="192.168.2.0/24", enabled=True))
    called = False

    async def operation(_):
        nonlocal called
        called = True
        return set(), {}, set(), set()

    with pytest.raises(PermissionError):
        await service.scan(network.id, operation)
    await service.start()
    assert not called and not service.tasks


@pytest.mark.asyncio
async def test_scheduler_uses_configured_interval_and_stops(monkeypatch):
    service = NetworkDiscovery(Store(), False, ("192.168.2.0/24",))
    network = await service.add(
        Network(name="Home", cidr="192.168.2.0/24", enabled=True, interval_seconds=300)
    )
    ticks = []

    async def immediate(_):
        ticks.append(network.id)
        service.stopping = True

    async def sleep(_):
        return None

    monkeypatch.setattr("app.network_discovery.asyncio.sleep", sleep)
    service.scan = immediate
    await service.start()
    await asyncio.gather(*service.tasks)
    assert ticks == [network.id]
    await service.close()


@pytest.mark.asyncio
async def test_sqlite_persistence_round_trip(tmp_path):
    store = SQLiteStore(tmp_path / "ops.db")
    first = NetworkDiscovery(store, False, ("192.168.2.0/24",))
    await first.load()
    await first.add(Network(name="Home", cidr="192.168.2.0/24"))
    second = NetworkDiscovery(store, False, ("192.168.2.0/24",))
    await second.load()
    assert len(second.networks) == 1
    await store.close()


@pytest.mark.asyncio
async def test_active_probe_uses_only_fixed_https_port(monkeypatch):
    import app.network_discovery as module

    ports = []

    class Writer:
        def close(self):
            pass

        async def wait_closed(self):
            pass

    async def opened(host, port):
        ports.append(port)
        return None, Writer()

    monkeypatch.setattr(module.asyncio, "open_connection", opened)
    assert await module.probe_tcp("192.168.2.10") == "reachable"
    assert ports == [443]


def test_network_discovery_api_requires_existing_authentication(tmp_path):
    settings = Settings(
        api_token="secret",
        database_path=tmp_path / "ops.db",
        reverse_dns_networks=("192.168.2.0/24",),
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/network-discovery/networks").status_code == 401
        response = client.get(
            "/api/v1/network-discovery/networks",
            headers={"Authorization": "Bearer secret"},
        )
        assert response.status_code == 200
        created = client.post(
            "/api/v1/network-discovery/networks",
            headers={"Authorization": "Bearer secret"},
            json={"name": "Home", "cidr": "192.168.2.0/24", "enabled": True},
        )
        assert created.status_code == 201
        scan = client.post(
            f"/api/v1/network-discovery/networks/{created.json()['id']}/scan",
            headers={"Authorization": "Bearer secret"},
        )
        assert scan.status_code == 403


@pytest.mark.asyncio
async def test_deployment_authorization_and_exclusions_apply_to_scans():
    service = NetworkDiscovery(
        Store(),
        False,
        ("192.168.2.0/24",),
        ("192.168.2.128/25",),
    )
    network = await service.add(Network(name="Excluded", cidr="192.168.2.128/25", enabled=True))
    with pytest.raises(PermissionError):
        await service.scan(network.id)


@pytest.mark.asyncio
async def test_mac_upgrade_preserves_device_identity_and_acknowledgment():
    service = NetworkDiscovery(Store(), False, ("192.168.2.0/24",))
    network = await service.add(Network(name="Home", cidr="192.168.2.0/30", enabled=True))

    async def ip_only(_):
        return {"192.168.2.1"}, {}, {"192.168.2.1"}, set()

    async def with_mac(_):
        return {"192.168.2.1"}, {"192.168.2.1": "aa:bb:cc:dd:ee:ff"}, {"192.168.2.1"}, set()

    await service.scan(network.id, ip_only)
    await service.acknowledge()
    await service.scan(network.id, with_mac)
    await service.scan(network.id, ip_only)
    assert len(service.devices) == 1
    key, device = next(iter(service.devices.items()))
    assert key == device.id
    assert device.mac == "aa:bb:cc:dd:ee:ff"
    assert device.acknowledged
