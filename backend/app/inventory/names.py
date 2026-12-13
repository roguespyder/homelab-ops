"""Offline hostname evidence. No resolver or name service calls."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from uuid import UUID

from app.core.config import Settings
from app.inventory.network import Device


@dataclass(frozen=True)
class Name:
    value: str
    source: str
    scope: str | None
    observed_at: datetime
    confidence: float | None
    address: str | None = None
    observation: UUID | None = None


def hostname(raw: str) -> str | None:
    name = raw.removesuffix(".").lower()
    if len(name) <= 253 and all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in name.split(".")
    ):
        return name
    return None


def load_names(settings: Settings) -> dict[str, list[Name]]:
    records = defaultdict(list)
    if settings.demo_enabled:
        return {}
    for source, path in [("hosts", settings.hosts_file), ("operator", settings.hostname_mappings)]:
        if not path:
            continue
        try:
            with path.open(encoding="utf-8") as stream:
                stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC)
                for line in stream:
                    parts = line.partition("#")[0].split()
                    scoped = source == "operator"
                    if len(parts) < 2 + scoped:
                        continue
                    scope = parts.pop(0) if scoped else None
                    try:
                        ip = ip_address(parts.pop(0))
                    except ValueError:
                        continue
                    if "%" in str(ip) or (ip.is_link_local and not scope):
                        continue
                    for raw in parts:
                        if name := hostname(raw):
                            records[str(ip)].append(
                                Name(name, source, scope, stamp, 0.8 if scoped else 0.4, str(ip))
                            )
        except (OSError, UnicodeError):
            continue
    return dict(records)


def names(device: Device, records: dict[str, list[Name]]) -> list[Name]:
    evidence = {}
    for event in device.history:
        for item in event.identifiers:
            if item.identifier_type in ("hostname", "fqdn") and item.scope in (None, device.scope):
                if name := hostname(item.value):
                    evidence.setdefault(
                        (name, event.provider_id, item.scope),
                        Name(
                            name,
                            event.provider_id,
                            item.scope,
                            event.observed_at,
                            event.confidence,
                            observation=event.id,
                        ),
                    )
    for ip in sorted(device.addresses):
        for record in records.get(ip, []):
            if record.scope in (None, device.scope) and device.instance == "local":
                evidence[(record.value, record.source, record.scope, ip)] = record
    return list(evidence.values())
