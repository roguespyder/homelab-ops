"""Authorized, bounded neighbor-table discovery and durable device inventory."""

import asyncio
import ipaddress
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ADDRESSES = 256
MIN_INTERVAL = 300


def stamp() -> str:
    return datetime.now(UTC).isoformat()


class Network(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=80)
    cidr: str
    description: str | None = Field(default=None, max_length=240)
    enabled: bool = False
    interval_seconds: int = Field(default=3600, ge=MIN_INTERVAL, le=604800)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Network name cannot be blank")
        return value

    @field_validator("cidr")
    @classmethod
    def private_cidr(cls, value: str) -> str:
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError as exc:
            raise ValueError("Invalid IPv4 CIDR") from exc
        if not isinstance(network, ipaddress.IPv4Network) or not network.is_private:
            raise ValueError("Only private IPv4 networks are permitted")
        if network.network_address.is_loopback or network.network_address.is_link_local or network.network_address.is_multicast or network.network_address.is_unspecified:
            raise ValueError("Inappropriate network")
        if network.num_addresses > MAX_ADDRESSES:
            raise ValueError("Network exceeds address limit")
        return str(network)


class Device(BaseModel):
    id: str
    ip: str
    hostname: str | None = None
    mac: str | None = None
    network_id: uuid.UUID
    first_seen: str
    last_seen: str
    last_successful: str
    reachable: bool = True
    new: bool = True
    acknowledged: bool = False


class Scan(BaseModel):
    id: uuid.UUID
    network_id: uuid.UUID
    status: str
    started_at: str
    completed_at: str | None = None
    duration_seconds: float | None = None
    results: int = 0
    error: str | None = None


def neighbor_rows() -> list[dict[str, str | None]]:
    """Read kernel neighbor cache without issuing packets or shell commands."""
    rows = []
    for line in Path("/proc/net/arp").read_text().splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 6 and parts[2] != "0x0":
            rows.append({"ip": parts[0], "mac": parts[3].lower(), "hostname": None})
    return rows


class NetworkDiscovery:
    def __init__(self, path: Path | None, demo: bool):
        self.path = path
        self.demo = demo
        self.lock = asyncio.Lock()
        self.networks: dict[uuid.UUID, Network] = {}
        self.devices: dict[str, Device] = {}
        self.scans: list[Scan] = []
        self.baselined: set[uuid.UUID] = set()

    def _save(self) -> None:
        if not self.path or self.demo:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"networks": [x.model_dump(mode="json") for x in self.networks.values()],
                "devices": [x.model_dump(mode="json") for x in self.devices.values()],
                "scans": [x.model_dump(mode="json") for x in self.scans[-100:]],
                "baselined": [str(x) for x in self.baselined]}
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        fd = __import__("os").open(temporary, __import__("os").O_WRONLY | __import__("os").O_CREAT | __import__("os").O_TRUNC, 0o600)
        with __import__("os").fdopen(fd, "w") as stream:
            stream.write(json.dumps(data))
        temporary.replace(self.path)

    def load(self) -> None:
        if self.path and self.path.is_file() and not self.demo:
            data = json.loads(self.path.read_text())
            self.networks = {n.id: n for n in map(Network.model_validate, data.get("networks", []))}
        self.devices = {d.id: d for d in map(Device.model_validate, data.get("devices", []))}
            self.scans = list(map(Scan.model_validate, data.get("scans", [])))
            self.baselined = {uuid.UUID(x) for x in data.get("baselined", [])}

    def add(self, network: Network) -> Network:
        for existing in self.networks.values():
            if existing.id != network.id and ipaddress.ip_network(existing.cidr).overlaps(ipaddress.ip_network(network.cidr)):
                raise ValueError("Overlapping networks are not permitted")
        previous = self.networks.get(network.id)
        self.networks[network.id] = network
        try:
            self._save()
        except Exception:
            if previous:
                self.networks[network.id] = previous
            else:
                self.networks.pop(network.id, None)
            raise
        return network

    async def scan(self, key: uuid.UUID, operation=neighbor_rows) -> Scan:
        if self.demo:
            raise PermissionError("Network discovery is unavailable in demo mode")
        if self.lock.locked():
            raise RuntimeError("A network scan is already running")
        network = self.networks.get(key)
        if not network or not network.enabled:
            raise PermissionError("Network is not enabled")
        async with self.lock:
            started = datetime.now(UTC)
            result = Scan(id=uuid.uuid4(), network_id=key, status="running", started_at=started.isoformat())
            self.scans.append(result)
            self._save()
            try:
                rows = await asyncio.wait_for(asyncio.to_thread(operation), timeout=20)
                count = 0
                baseline = key not in self.baselined
                for row in rows:
                    address = ipaddress.ip_address(row["ip"])
                    if address not in ipaddress.ip_network(network.cidr):
                        continue
                    mac = row.get("mac")
                    identity = "mac:" + mac if mac else "ip:" + str(address) + ":" + str(key)
                    if mac:
                        prior = next((d for d in self.devices.values() if d.network_id == key and d.ip == str(address) and not d.mac), None)
                        if prior:
                            identity = prior.id
                            prior.mac = mac
                            self.devices.pop("ip:" + str(address) + ":" + str(key), None)
                    now = stamp()
                    device = self.devices.get(identity)
                    if device:
                        device.ip = str(address); device.last_seen = now; device.last_successful = now
                        device.reachable = True
                        if row.get("hostname"): device.hostname = row["hostname"]
                    else:
                        hostname = row.get("hostname")
                        if not hostname:
                            hostname = None
                        self.devices[identity] = Device(id=identity, ip=str(address), hostname=hostname,
                            mac=mac, network_id=key, first_seen=now, last_seen=now, last_successful=now,
                            new=not baseline)
                    count += 1
                self.baselined.add(key)
                result.status = "success"; result.results = count
            except TimeoutError:
                result.status = "failed"; result.error = "Discovery timed out"
            except asyncio.CancelledError:
                result.status = "cancelled"; result.error = "Discovery cancelled"
                result.completed_at = stamp()
                result.duration_seconds = (datetime.now(UTC) - started).total_seconds()
                self._save()
                raise
            except Exception:
                result.status = "failed"; result.error = "Neighbor table unavailable"
            result.completed_at = stamp()
            result.duration_seconds = (datetime.now(UTC) - started).total_seconds()
            self._save()
            return result

    def acknowledge(self, key: str) -> None:
        device = self.devices.get(key)
        if not device: raise KeyError(key)
        old = device.acknowledged, device.new
        device.acknowledged = True; device.new = False
        try: self._save()
        except Exception:
            device.acknowledged, device.new = old
            raise

    def acknowledge_all(self) -> None:
        old = [(d, d.acknowledged, d.new) for d in self.devices.values()]
        for device in self.devices.values():
            device.acknowledged = True; device.new = False
        try: self._save()
        except Exception:
            for device, acknowledged, new in old:
                device.acknowledged, device.new = acknowledged, new
            raise
