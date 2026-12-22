"""Read-only iproute2 snapshots in the backend network namespace."""

import asyncio
import json
import re
import shutil
import sys
from abc import ABC, abstractmethod
from enum import Enum
from ipaddress import ip_address
from pathlib import Path

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryError,
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
    DiscoveryScope,
    IPAddress,
)
from app.discovery.models import (
    DiscoveryCapability,
    DiscoveryMode,
    ProviderHealth,
    ProviderHealthStatus,
    ProviderMetadata,
)
from app.domain.assets import AssetIdentifier, IdentifierType
from app.domain.base import utc_now
from app.domain.observations import AssetObservation

MAX_BYTES = 1024 * 1024
TIMEOUT = 5


class Snapshot(Enum):
    LINKS = ("-details", "address", "show")
    ROUTES4 = ("-4", "route", "show", "table", "all")
    ROUTES6 = ("-6", "route", "show", "table", "all")
    NEIGHBORS = ("neighbor", "show", "nud", "all")


def executable() -> str | None:
    if sys.platform != "linux":
        return None
    path = shutil.which("ip", path="/usr/sbin:/usr/bin:/sbin:/bin")
    # BusyBox ip lacks the JSON output required by the snapshot parser.
    if path and Path(path).resolve().name != "busybox":
        return path
    return None


async def collect(snapshot: Snapshot) -> list[dict]:
    path = executable()
    if not path:
        raise FileNotFoundError
    async with asyncio.timeout(TIMEOUT):
        process = await asyncio.create_subprocess_exec(
            path,
            "-json",
            *snapshot.value,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={"LC_ALL": "C"},
        )
        try:
            data = bytearray()
            while chunk := await process.stdout.read(65536):
                if len(data) + len(chunk) > MAX_BYTES:
                    raise ValueError
                data.extend(chunk)
            if await process.wait():
                raise OSError
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                # Drain the bounded pipe after killing so wait cannot block on backpressure.
                await process.communicate()
    rows = json.loads(data.decode())
    if not isinstance(rows, list) or len(rows) > 4096 or not all(isinstance(r, dict) for r in rows):
        raise ValueError
    return rows


def metadata(key: str, name: str, capability: DiscoveryCapability) -> ProviderMetadata:
    return ProviderMetadata(
        provider_id=key,
        name=name,
        description=f"{name} in the local Linux network namespace",
        version="1",
        capabilities={capability},
        discovery_modes={DiscoveryMode.PASSIVE},
    )


def address(value: str, family: int | None = None) -> IPAddress:
    if not isinstance(value, str) or "%" in value:
        raise ValueError
    ip = ip_address(value)
    if family and ip.version != family:
        raise ValueError
    return ip


def excluded(ip: IPAddress, scope: DiscoveryScope) -> bool:
    return any(ip in net for net in scope.excluded_networks)


def mac(value: str | None) -> str | None:
    if value and re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value):
        if int(value[:2], 16) % 2 == 0 and value != "00:00:00:00:00:00":
            return value.lower()
    return None


def identifier(kind: IdentifierType, value: str, dev: str) -> AssetIdentifier:
    return AssetIdentifier(identifier_type=kind, value=value, scope=f"local/{dev}")


def ip_id(ip: IPAddress, dev: str) -> AssetIdentifier:
    return identifier(IdentifierType(f"ipv{ip.version}"), str(ip), dev)


class LinuxProvider(ABC):
    metadata: ProviderMetadata
    provider_instance_id = "local"

    async def check_health(self) -> ProviderHealth:
        available = executable() is not None
        return ProviderHealth(
            provider_id=self.metadata.provider_id,
            provider_instance_id=self.provider_instance_id,
            status=ProviderHealthStatus.HEALTHY if available else ProviderHealthStatus.UNAVAILABLE,
            message=None if available else "Linux iproute2 required",
        )

    @abstractmethod
    async def read(self, scope: DiscoveryScope) -> list[tuple[list[AssetIdentifier], dict]]:
        """Return weak identifiers and normalized attributes per observation."""

    def observations(self, source, evidence):
        """Allow a provider to attach snapshot-wide facts after exclusion filtering."""
        return [
            AssetObservation(**source, identifiers=ids, attributes=attrs) for ids, attrs in evidence
        ]

    async def discover(self, context: DiscoveryContext) -> DiscoveryResult:
        started = utc_now()
        source = context.model_dump(
            include={"provider_id", "provider_instance_id", "discovery_run_id"}
        )
        try:
            async with asyncio.timeout(context.timeout_seconds):
                evidence = await self.read(context.scope)
                observations = self.observations(source, evidence)
        except TimeoutError:
            code = DiscoveryErrorCode.TIMEOUT
        except PermissionError:
            code = DiscoveryErrorCode.AUTHORIZATION
        except OSError:
            code = DiscoveryErrorCode.UNAVAILABLE
        except ValueError, TypeError, KeyError, RecursionError:
            code = DiscoveryErrorCode.INVALID_RESPONSE
        else:
            return DiscoveryResult(
                **source,
                started_at=started,
                status=DiscoveryRunStatus.SUCCESS,
                observations=observations,
            )
        return DiscoveryResult(
            **source,
            started_at=started,
            status=DiscoveryRunStatus.FAILED,
            errors=[DiscoveryError(code=code, message="Local network snapshot failed")],
        )
