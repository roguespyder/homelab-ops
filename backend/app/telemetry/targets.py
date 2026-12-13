"""Scrape inventory is evidence only. Never follow target URLs."""

import math
import re
from datetime import datetime

from pydantic import BaseModel

from .client import Client, Unavailable

LABELS = set(
    "job instance exporter app component cluster node namespace pod container service uid".split()
)
HINTS = {
    "Node Exporter": r"node[-_ ]?exporter",
    "kube-state-metrics": r"kube[-_ ]?state[-_ ]?metrics",
    "Kubernetes": r"kubelet|cadvisor|kube-apiserver",
    "NVIDIA/DCGM": r"nvidia|dcgm",
    "Blackbox": r"blackbox",
    "Alertmanager": r"alertmanager",
    "Prometheus": r"prometheus",
}


def labels(raw, allowed=LABELS):
    if not isinstance(raw, dict):
        return {}
    return {
        k: v
        for k, v in raw.items()
        if k in allowed
        and isinstance(v, str)
        and re.fullmatch(r"[\w.:/\[\] -]{1,200}", v, re.ASCII)
        and not re.search(r"(?i)bearer |basic |password|token|secret", v)
    }


def classify(values):
    hint = " ".join(values.get(k, "") for k in ("exporter", "component", "app", "job"))
    return next(
        (name for name, pattern in HINTS.items() if re.search(pattern, hint, re.I)), "Other"
    )


class Target(BaseModel):
    source: str
    dropped: bool
    health: str
    labels: dict[str, str]
    exporter: str
    last_scrape: datetime | None
    seconds: float | None
    interval: str | None
    timeout: str | None
    error: str | None


def timestamp(value):
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo and dt.year > 1:
                return dt
        except ValueError:
            pass
    return None


def duration(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9.smhdwy]{1,20}", value):
        return value
    return None


def parse(source, row, dropped, mappings=None):
    raw = row.get("discoveredLabels", {}) if dropped else row.get("labels", {})
    if not isinstance(raw, dict):
        raise Unavailable
    raw = dict(raw)
    for key, alias in (mappings or {}).items():
        if key in LABELS and alias in raw:
            raw.setdefault(key, raw[alias])
    values = labels(raw)
    if dropped and "instance" not in values:
        values.update(labels({"instance": raw.get("__address__")}))
    seconds = row.get("lastScrapeDuration")
    health = row.get("health")
    return Target(
        source=source,
        dropped=dropped,
        labels=values,
        exporter=classify(values),
        health="dropped" if dropped else health if health in ("up", "down") else "unknown",
        last_scrape=timestamp(row.get("lastScrape")),
        seconds=seconds
        if type(seconds) in (float, int) and 0 <= seconds <= 86400 and math.isfinite(seconds)
        else None,
        interval=duration(row.get("scrapeInterval")),
        timeout=duration(row.get("scrapeTimeout")),
        error="Scrape failed" if row.get("lastError") else None,
    )


async def targets(client: Client):
    payload = await client.read("targets", state="any")
    data = payload["data"]
    result = []
    partial = bool(payload.get("warnings"))
    if "activeTargets" not in data:
        raise Unavailable
    for key in ("activeTargets", "droppedTargets"):
        rows = data.get(key, [])
        if not isinstance(rows, list) or len(rows) + len(result) > 10000:
            raise Unavailable
        for row in rows:
            if isinstance(row, dict):
                try:
                    result.append(
                        parse(
                            client.config.id, row, key == "droppedTargets", client.config.mappings
                        )
                    )
                    continue
                except Unavailable:
                    pass
            partial = True
    return result, partial
