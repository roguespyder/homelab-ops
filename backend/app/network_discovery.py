"""Bounded, explicitly authorized IPv4 reachability discovery."""

import asyncio
import ipaddress
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ADDRESSES = 256
MIN_INTERVAL = 300


def now() -> str:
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
    def valid_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Network name cannot be blank")
        return value.strip()

    @field_validator("cidr")
    @classmethod
    def valid_cidr(cls, value: str) -> str:
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError as exc:
            raise ValueError("Invalid IPv4 CIDR") from exc
        private_ranges = (
            ipaddress.ip_network("10.0.0.0/8"),
            ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16"),
        )
        if (
            not isinstance(network, ipaddress.IPv4Network)
            or not any(network.subnet_of(allowed) for allowed in private_ranges)
            or network.network_address.is_loopback
            or network.network_address.is_link_local
            or network.network_address.is_multicast
            or network.network_address.is_unspecified
            or network.num_addresses > MAX_ADDRESSES
        ):
            raise ValueError("CIDR must be an eligible private IPv4 range of at most 256 addresses")
        return str(network)


class Device(BaseModel):
    id: str
    ip: str
    hostname: str | None = None
    mac: str | None = None
    network_id: uuid.UUID
    first_seen: str
    last_seen: str
    last_successful: str | None = None
    reachability: str = "unknown"  # reachable, unreachable, unknown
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


async def probe_tcp(address: str, timeout: float = 0.35, port: int = 443) -> str:
    """One bounded TCP connect attempt to a fixed web-service port."""
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(address, port), timeout)
        writer.close()
        await writer.wait_closed()
        return "reachable"
    except ConnectionRefusedError:
        return "reachable"
    except ConnectionResetError:
        return "reachable"
    except TimeoutError:
        return "unknown"
    except OSError:
        return "unreachable"


def arp_evidence() -> dict[str, str]:
    """Return valid local ARP entries as supplemental MAC evidence."""
    try:
        lines = Path("/proc/net/arp").read_text(encoding="ascii").splitlines()[1:]
    except OSError:
        return {}
    evidence = {}
    for line in lines:
        fields = line.split()
        if len(fields) >= 6 and fields[2] != "0x0":
            try:
                address = str(ipaddress.IPv4Address(fields[0]))
            except ipaddress.AddressValueError:
                continue
            if (
                fields[3] != "00:00:00:00:00:00"
                and len(fields[3]) == 17
                and all(c in "0123456789abcdefABCDEF:" for c in fields[3])
            ):
                evidence[address] = fields[3].lower()
    return evidence


async def discover(network: Network) -> tuple[set[str], dict[str, str], set[str], set[str]]:
    """Probe configured addresses under hard concurrency, host and time bounds."""
    targets = [str(ip) for ip in ipaddress.ip_network(network.cidr).hosts()]
    semaphore = asyncio.Semaphore(16)

    async def one(address: str) -> tuple[str, str]:
        async with semaphore:
            status = await probe_tcp(address)
            if status != "reachable":
                fallback = await probe_tcp(address, port=80)
                if fallback == "reachable" or fallback == "unknown":
                    status = fallback
            return address, status

    async with asyncio.timeout(15):
        results = await asyncio.gather(*(one(address) for address in targets))
    return (
        {ip for ip, status in results if status == "reachable"},
        arp_evidence(),
        set(targets),
        {ip for ip, status in results if status == "unknown"},
    )


class NetworkDiscovery:
    def __init__(self, store, demo: bool, authorized_networks=(), excluded_networks=()):
        self.store = store
        self.demo = demo
        self.authorized_networks = tuple(ipaddress.ip_network(n) for n in authorized_networks)
        self.excluded_networks = tuple(ipaddress.ip_network(n) for n in excluded_networks)
        self.lock = asyncio.Lock()
        self.state_lock = asyncio.Lock()
        self.networks: dict[uuid.UUID, Network] = {}
        self.devices: dict[str, Device] = {}
        self.scans: list[Scan] = []
        self.baselined: set[uuid.UUID] = set()
        self.tasks: list[asyncio.Task] = []
        self.stopping = False

    def _data(self) -> str:
        return json.dumps(
            {
                "networks": [x.model_dump(mode="json") for x in self.networks.values()],
                "devices": [x.model_dump(mode="json") for x in self.devices.values()],
                "scans": [x.model_dump(mode="json") for x in self.scans[-100:]],
                "baselined": [str(x) for x in self.baselined],
            }
        )

    async def persist(self) -> None:
        if not self.demo:
            data = self._data()
            await self.store.transact(lambda repo: repo.save_network_discovery_state(data))

    async def load(self) -> None:
        if self.demo:
            return
        data = await self.store.transact(lambda repo: repo.network_discovery_state())
        if data:
            value = json.loads(data)
            self.networks = {
                x.id: x for x in map(Network.model_validate, value.get("networks", []))
            }
            self.devices = {x.id: x for x in map(Device.model_validate, value.get("devices", []))}
            self.scans = list(map(Scan.model_validate, value.get("scans", [])))
            self.baselined = {uuid.UUID(x) for x in value.get("baselined", [])}
            for run in self.scans:
                if run.status == "running":
                    run.status = "cancelled"
                    run.error = "Discovery interrupted by restart"
                    run.completed_at = now()
            await self.persist()

    async def add(self, network: Network) -> Network:
        async with self.state_lock:
            if self.lock.locked():
                raise ValueError("Network configuration cannot change during a scan")
            previous = self.networks.get(network.id)
            if previous and previous.cidr != network.cidr:
                if any(d.network_id == network.id for d in self.devices.values()):
                    raise ValueError("Network has retained inventory")
                self.baselined.discard(network.id)
            for existing in self.networks.values():
                if existing.id != network.id and ipaddress.ip_network(existing.cidr).overlaps(
                    ipaddress.ip_network(network.cidr)
                ):
                    raise ValueError("Overlapping networks are not permitted")
            self.networks[network.id] = network
            await self.persist()
        return network

    async def delete(self, key: uuid.UUID) -> None:
        async with self.state_lock:
            if self.lock.locked():
                raise RuntimeError("Network configuration cannot change during a scan")
            if any(d.network_id == key for d in self.devices.values()):
                raise RuntimeError("Network has retained inventory")
            self.networks.pop(key, None)
            self.baselined.discard(key)
            await self.persist()

    async def scan(self, key: uuid.UUID, operation=discover) -> Scan:
        if self.demo:
            raise PermissionError("Network discovery unavailable in demo mode")
        if self.lock.locked():
            raise RuntimeError("A network scan is already running")
        network = self.networks.get(key)
        if not network or not network.enabled:
            raise PermissionError("Network is not enabled")
        target = ipaddress.ip_network(network.cidr)
        if not any(target.subnet_of(allowed) for allowed in self.authorized_networks) or any(
            target.overlaps(excluded) for excluded in self.excluded_networks
        ):
            raise PermissionError("Network is outside deployment discovery authorization")
        async with self.lock:
            start = datetime.now(UTC)
            run = Scan(
                id=uuid.uuid4(), network_id=key, status="running", started_at=start.isoformat()
            )
            self.scans.append(run)
            self.scans = self.scans[-100:]
            await self.persist()
            try:
                reachable, arp, attempted, unknown = await operation(network)
                authorized = ipaddress.ip_network(network.cidr)
                arp = {ip: mac for ip, mac in arp.items() if ipaddress.ip_address(ip) in authorized}
                reachable = {ip for ip in reachable if ipaddress.ip_address(ip) in authorized}
                attempted = {ip for ip in attempted if ipaddress.ip_address(ip) in authorized}
                unknown = {ip for ip in unknown if ipaddress.ip_address(ip) in authorized}
                baseline = key not in self.baselined
                observed = set(reachable) | set(arp)
                for ip in observed:
                    mac = arp.get(ip)
                    identity = f"mac:{key}:{mac}" if mac else f"ip:{key}:{ip}"
                    prior = self.devices.get(identity)
                    if not prior:
                        prior = (
                            next(
                                (
                                    d
                                    for d in self.devices.values()
                                    if d.network_id == key and d.ip == ip and not d.mac
                                ),
                                None,
                            )
                            if mac
                            else next(
                                (
                                    d
                                    for d in self.devices.values()
                                    if d.network_id == key and d.ip == ip
                                ),
                                None,
                            )
                        )
                        if prior:
                            self.devices.pop(prior.id, None)
                            identity = f"mac:{key}:{mac}" if mac else prior.id
                            prior.id = identity
                            self.devices[identity] = prior
                    stamp = now()
                    if prior:
                        prior.ip = ip
                        prior.mac = mac or prior.mac
                        prior.last_seen = stamp
                        if ip in reachable:
                            prior.reachability = "reachable"
                            prior.last_successful = stamp
                    else:
                        self.devices[identity] = Device(
                            id=identity,
                            ip=ip,
                            mac=mac,
                            network_id=key,
                            first_seen=stamp,
                            last_seen=stamp,
                            last_successful=stamp if ip in reachable else None,
                            reachability="reachable" if ip in reachable else "unknown",
                            new=not baseline,
                        )
                for device in self.devices.values():
                    if device.network_id == key:
                        if device.ip in attempted:
                            device.reachability = (
                                "reachable"
                                if device.ip in reachable
                                else "unknown"
                                if device.ip in arp or device.ip in unknown
                                else "unreachable"
                            )
                        elif device.ip not in observed:
                            device.reachability = "unknown"
                self.baselined.add(key)
                run.status = "success"
                run.results = len(observed)
            except asyncio.CancelledError:
                run.status = "cancelled"
                run.error = "Discovery cancelled"
                run.completed_at = now()
                run.duration_seconds = (datetime.now(UTC) - start).total_seconds()
                await self.persist()
                raise
            except TimeoutError:
                run.status = "failed"
                run.error = "Discovery timed out"
            except Exception:
                run.status = "failed"
                run.error = "Discovery failed"
            run.completed_at = now()
            run.duration_seconds = (datetime.now(UTC) - start).total_seconds()
            await self.persist()
            return run

    async def acknowledge(self, key: str | None = None) -> None:
        async with self.state_lock:
            for device in self.devices.values():
                if key is None or key == device.id:
                    device.acknowledged = True
                    device.new = False
            await self.persist()

    async def start(self) -> None:
        if self.demo:
            return
        self.stopping = False
        for network in self.networks.values():
            if network.enabled:
                self.tasks.append(
                    asyncio.create_task(self._periodic(network.id, network.interval_seconds))
                )

    async def refresh_schedule(self) -> None:
        if self.demo:
            return
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        if not self.stopping:
            await self.start()

    async def _periodic(self, key: uuid.UUID, interval: int) -> None:
        while not self.stopping:
            await asyncio.sleep(interval)
            try:
                await self.scan(key)
            except PermissionError, RuntimeError:
                continue

    async def close(self) -> None:
        self.stopping = True
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
