"""Untrusted text only. Never relay receivers, generator URLs or arbitrary annotations."""

import hashlib
import json
import re

from .metrics import reviewed
from .targets import labels, timestamp


def annotation(value):
    if not isinstance(value, str) or not value.isprintable() or len(value) > 320:
        return None
    if re.search(
        r"(?i)bearer|basic |password|secret|token|credential|key|://|@|[A-Za-z0-9_-]{32}", value
    ):
        return None
    return value


async def alerts(client, resolve):
    rows = await client.read(
        "alerts", active="true", silenced="true", inhibited="true", unprocessed="true"
    )
    result = {}
    partial = False
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("labels"), dict):
            partial = True
            continue
        raw = row["labels"]
        values = reviewed(client.config, raw)
        info = labels(raw, {"alertname", "severity"})
        status = row.get("status")
        notes = row.get("annotations", {})
        if not isinstance(status, dict) or not isinstance(notes, dict) or not info.get("alertname"):
            partial = True
            continue
        flags = [name for name in ("silenced", "inhibited", "muted") if status.get(name + "By")]
        state = status.get("state")
        if state not in ("active", "suppressed", "unprocessed"):
            state = "unknown"
        key = hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()
        result[key] = dict(
            key=key,
            name=info["alertname"],
            severity=info.get("severity", "unknown").lower(),
            state=state,
            flags=flags,
            labels=values,
            match=resolve(values),
            start=timestamp(row.get("startsAt")),
            updated=timestamp(row.get("updatedAt")),
            annotations={
                k: v for k in ("summary", "description") if (v := annotation(notes.get(k)))
            },
        )
    return list(result.values()), partial
