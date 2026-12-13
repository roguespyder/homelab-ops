"""IEEE registration hints for globally administered unicast addresses."""

import csv
import re

from app.core.config import Settings
from app.discovery.providers.linux import mac

WIDTHS = {"MA-L": 6, "MA-M": 7, "MA-S": 9}


def allocations(settings: Settings) -> dict[str, str | None]:
    if settings.demo_enabled or not settings.ieee_file:
        return {}
    table = {}
    try:
        with settings.ieee_file.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, strict=True):
                width = WIDTHS.get((row.get("Registry") or "").strip())
                prefix = (row.get("Assignment") or "").strip().upper()
                owner = (row.get("Organization Name") or "").strip()
                if width != len(prefix) or not re.fullmatch("[A-F0-9]+", prefix):
                    continue
                if (
                    not owner
                    or not owner.isprintable()
                    or len(owner) > 256
                    or owner.lower() == "private"
                ):
                    table[prefix] = None
                elif table.setdefault(prefix, owner) != owner:
                    table[prefix] = None
    except (OSError, UnicodeError, csv.Error):
        return {}
    return table


def vendor(hardware: str | None, table: dict[str, str | None]) -> str | None:
    link = mac(hardware)
    if not link or int(link[:2], 16) & 2:
        return None
    digits = link.replace(":", "").upper()
    for width in (9, 7, 6):
        prefix = digits[:width]
        if prefix in table:
            return table[prefix]
    return None
