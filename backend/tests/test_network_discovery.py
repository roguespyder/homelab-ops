import uuid

import pytest

from app.network_discovery import Network, NetworkDiscovery


def test_cidr_is_normalized_and_restricted():
    assert Network(name="Home", cidr="192.168.2.4/24").cidr == "192.168.2.0/24"
    for cidr in ("8.8.8.0/24", "127.0.0.0/24", "169.254.1.0/24", "10.0.0.0/16"):
        with pytest.raises(ValueError):
            Network(name="invalid", cidr=cidr)


@pytest.mark.asyncio
async def test_scan_baseline_arrival_and_acknowledgment(tmp_path):
    service = NetworkDiscovery(tmp_path / "network.json", False)
    network = service.add(Network(name="Authorized", cidr="192.168.2.0/24", enabled=True))
    rows = [{"ip": "192.168.2.10", "mac": "aa:bb:cc:dd:ee:ff", "hostname": None}]
    first = await service.scan(network.id, lambda: rows)
    assert first.status == "success"
    assert next(iter(service.devices.values())).new is False
    rows.append({"ip": "192.168.2.11", "mac": "aa:bb:cc:dd:ee:01", "hostname": "host"})
    await service.scan(network.id, lambda: rows)
    arriving = service.devices["mac:aa:bb:cc:dd:ee:01"]
    assert arriving.new
    service.acknowledge(arriving.id)
    assert not arriving.new and arriving.acknowledged


@pytest.mark.asyncio
async def test_demo_and_disabled_network_are_isolated():
    service = NetworkDiscovery(None, True)
    network = service.add(Network(name="Home", cidr="192.168.2.0/24"))
    with pytest.raises(PermissionError):
        await service.scan(network.id)
    assert not service.devices


def test_overlapping_ranges_rejected():
    service = NetworkDiscovery(None, False)
    service.add(Network(name="one", cidr="192.168.2.0/24"))
    with pytest.raises(ValueError):
        service.add(Network(id=uuid.uuid4(), name="two", cidr="192.168.2.0/25"))
