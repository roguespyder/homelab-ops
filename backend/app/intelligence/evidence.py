"""Turn recorded facts into findings without running discovery or probing a source.

The API gets dated evidence. The provider gets a smaller allowlist built in
providers.py. Adding a field here must never implicitly add it to a prompt.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import AwareDatetime, Field, model_validator

from app.domain.assets import AssetType
from app.domain.base import DomainModel
from app.inventory.applications import configured
from app.inventory.kube_health import FRESHNESS
from app.inventory.resources import health_counts
from app.persistence.contracts import Repositories
from app.telemetry.metrics import PRESSURE

Signal = Literal["healthy", "degraded", "critical", "unknown", "stale"]
Intent = Literal["workload", "attention", "evidence", "summary"]
Source = Literal["inventory", "kubernetes", "monitor", "telemetry", "discovery"]
Metric = Literal["cpu", "memory", "filesystem", "inode_usage"]
LIVE_WINDOW = timedelta(minutes=5)


class Question(DomainModel):
    """Keep operator text local to request handling and out of object representations."""

    question: str = Field(min_length=1, max_length=1000, repr=False)

    def intent(self) -> Intent:
        """Choose one topic by keyword. Names and time ranges have no query semantics."""
        text = self.question.lower()
        if "workload" in text:
            return "workload"
        if "evidence" in text:
            return "evidence"
        if "attention" in text:
            return "attention"
        return "summary"


class Evidence(DomainModel):
    """One dated signal. A resource can have multiple independently citable samples."""

    id: UUID
    resource: UUID
    source: Source
    instance: UUID
    run: UUID | None = None
    kind: AssetType
    observed_at: AwareDatetime | None
    freshness: Literal["fresh", "stale", "missing", "future"]
    signal: Signal
    metric: Metric | None = None
    percent: float | None = Field(None, ge=0, le=100)

    @model_validator(mode="after")
    def consistent(self):
        """Prevent a missing, stale or future sample from asserting current health."""
        if (self.observed_at is None) != (self.freshness == "missing"):
            raise ValueError("Missing observation timestamp")
        if self.freshness in ("missing", "future") and self.signal != "unknown":
            raise ValueError("Cannot assess an undated or future observation")
        if (self.freshness == "stale") != (self.signal == "stale"):
            raise ValueError("Inconsistent evidence freshness")
        if self.percent is not None and self.metric is None:
            raise ValueError("Utilization requires a metric")
        return self


class Finding(DomainModel):
    """An operator check tied to a specific resource and observation."""

    id: UUID
    evidence: UUID
    resource: UUID
    severity: Literal["critical", "warning", "unknown"]
    explanation: str
    uncertainty: str
    recommendation: str


class Assessment(DomainModel):
    """Global counts and status alongside the bounded set the operator can inspect."""

    collected_at: AwareDatetime
    status: Literal["healthy", "degraded", "critical", "unknown", "insufficient"]
    partial: bool
    gaps: list[str]
    total: int = Field(ge=0)
    omitted: int = Field(ge=0)
    evidence: list[Evidence]
    findings: list[Finding]
    summary: str

    @model_validator(mode="after")
    def verify_references(self):
        """A finding must resolve inside this response, even after truncation."""
        resources = {i.id: i.resource for i in self.evidence}
        if len(resources) != len(self.evidence) or len(resources) + self.omitted != self.total:
            raise ValueError("Inconsistent evidence coverage")
        if any(resources.get(f.evidence) != f.resource for f in self.findings):
            raise ValueError("Unsubstantiated finding")
        return self


def evidence(now, stamp, source: Source, signal, **fields):
    """Age evidence at read time so cached successes and failures both expire."""
    window = LIVE_WINDOW if source in ("telemetry", "monitor") else FRESHNESS
    if stamp is None:
        freshness, signal = "missing", "unknown"
    elif stamp > now:
        freshness, signal = "future", "unknown"
    elif now - stamp >= window or signal == "stale":
        freshness, signal = "stale", "stale"
    else:
        freshness = "fresh"
    return Evidence(**fields, source=source, observed_at=stamp, signal=signal, freshness=freshness)


def contains_secret(value):
    """Exclude a record with a nested Kubernetes Secret even if its parent looks safe."""
    if isinstance(value, dict):
        return any(
            (key.casefold() == "kind" and str(child).strip().casefold() in {"secret", "secretlist"})
            or contains_secret(child)
            for key, child in value.items()
        )
    return isinstance(value, list) and any(contains_secret(child) for child in value)


def inventory(repo: Repositories, now: datetime):
    """Use discovery identities and the latest observation in one SQLite transaction."""
    items, gaps = [], []
    health = {}
    try:
        health_counts(repo, health)
    except Exception:
        health.clear()
        gaps.append("Kubernetes assessment unavailable")
    total = repo.asset_count(None, None, "")
    if total > 2000:
        gaps.append("Inventory limited to first 2000 assets")
    for offset in range(0, min(total, 2000), 100):
        for asset in repo.assets(limit=100, offset=offset):
            obs = next(iter(repo.observations(asset.id, limit=1)), None)
            if contains_secret(asset.attributes) or (obs and contains_secret(obs.attributes)):
                continue
            kube = obs and obs.provider_id == "kubernetes"
            # Reconciliation retains historical identities. A Kubernetes asset
            # missing from the current snapshot has no current health verdict.
            value = (
                health.get(str(asset.id), "unknown") if kube else obs.status if obs else "unknown"
            )
            signal = {"offline": "critical", "unhealthy": "critical", "online": "healthy"}.get(
                value, value
            )
            items.append(
                evidence(
                    now,
                    obs.observed_at if obs else None,
                    "kubernetes" if kube else "inventory",
                    signal,
                    id=obs.id if obs else uuid5(asset.id, "missing"),
                    resource=asset.id,
                    kind=asset.asset_type,
                    run=obs.discovery_run_id if obs else None,
                    instance=instance(obs.provider_id, obs.provider_instance_id)
                    if obs
                    else asset.id,
                )
            )
    if not items:
        gaps.append("No inventory evidence")
    return items, gaps


def instance(provider, key):
    """Scope local aliases to their provider without exposing them as display text."""
    return uuid5(NAMESPACE_URL, repr((provider, key)))


def discovery(repo: Repositories, now: datetime):
    """Report a coverage problem until a newer successful run supersedes it."""
    latest = {}
    for run in repo.run_summaries(None):
        key = instance(run["provider_id"], run["provider_instance_id"])
        stamp = datetime.fromisoformat(run["completed_at"])
        record = (stamp, run["discovery_run_id"], run["status"])
        if key not in latest or record > latest[key]:
            latest[key] = record
    return [
        evidence(
            now,
            stamp,
            "discovery",
            "degraded",
            id=run,
            run=run,
            resource=key,
            instance=key,
            kind="unknown",
        )
        for key, (stamp, run, status) in latest.items()
        if status != "success"
    ]


def monitoring(monitor, now):
    """Reuse the monitor's distinction between reachability and application health."""
    for row in configured(monitor, now):
        signal = row["health"]
        if row["availability"] == "unavailable" or signal == "unhealthy":
            signal = "critical"
        elif row["availability"] == "stale":
            signal = "stale"
        resource = instance(row["key"], row["generation"])
        yield evidence(
            now,
            row["observed"],
            "monitor",
            signal,
            id=uuid5(resource, str(row["observed"])),
            resource=resource,
            instance=resource,
            kind="application",
        )


def telemetry(state, now, gaps):
    """Treat connectivity and each pressure metric as separate evidence of coverage."""
    cache = state.telemetry_cache
    _, warning, critical = state.settings.utilization_thresholds
    for key, client in state.telemetry.items():
        if client.config.kind != "prometheus":
            continue
        stamp, connected = cache.status.get(key, (None, None))
        source = instance("telemetry", key)
        yield evidence(
            now,
            stamp,
            "telemetry",
            "healthy" if connected else "degraded",
            id=uuid5(source, str(stamp)),
            resource=source,
            instance=source,
            kind="service",
        )
        for metric in PRESSURE:
            complete, readings = cache.readings.get((key, metric), (False, []))
            if not complete or not readings:
                gaps.append(f"Missing or partial {metric} measurements")
            for series, asset, point in readings:
                stamp = datetime.fromtimestamp(point.timestamp, UTC) if point.timestamp else None
                value = point.value if point.state == "fresh" else None
                signal = "unknown"
                if value is not None:
                    signal = (
                        "critical"
                        if value >= critical
                        else "degraded"
                        if value >= warning
                        else "healthy"
                    )
                yield evidence(
                    now,
                    stamp,
                    "telemetry",
                    signal,
                    id=uuid5(series, str(stamp)),
                    instance=source,
                    resource=asset or series,
                    metric=metric,
                    percent=value,
                    kind="storage" if metric in ("filesystem", "inode_usage") else "compute_node",
                )


async def collect(state, now):
    """Keep usable sources when another read fails. Raw errors may contain private data."""
    store = state.discovery.store
    try:
        items, gaps = await store.transact(lambda repo: inventory(repo, now))
    except Exception:
        items, gaps = [], ["Inventory unavailable"]
    try:
        runs = await store.transact(lambda repo: discovery(repo, now))
        if runs:
            gaps.append("Incomplete discovery run")
            items.extend(runs)
    except Exception:
        gaps.append("Discovery history unavailable")
    try:
        items.extend(monitoring(state.monitor, now))
        if not state.monitor.applications:
            gaps.append("No endpoint monitoring configured")
    except Exception:
        gaps.append("Application monitoring unavailable")
    try:
        items.extend(telemetry(state, now, gaps))
        if not any(i.source == "telemetry" for i in items):
            gaps.append("No metrics source configured")
    except Exception:
        gaps.append("Telemetry unavailable")
    return items, gaps


def finding(item: Evidence):
    """Describe what needs checking without inferring a root cause from one sample."""
    target = item.kind.value.replace("_", " ")
    action = "Confirm availability and inspect the latest health check."
    uncertainty = "This observation does not establish the cause or duration."
    if item.metric:
        label = {
            "cpu": "CPU",
            "memory": "Memory",
            "filesystem": "Filesystem",
            "inode_usage": "Inode",
        }
        target = f"{label[item.metric]} utilization"
        if item.percent is not None:
            target += f" ({item.percent:g}%)"
        action = "Review utilization history and remaining capacity."
    elif item.source == "discovery":
        target = "Discovery coverage"
        action = "Inspect the latest run and verify the affected provider."
    elif item.source == "kubernetes":
        action = "Inspect the latest snapshot, readiness and related resources."
    elif item.source == "telemetry":
        target = "Metrics source connectivity"
        action = "Verify the source configuration and check telemetry status."
    if item.signal == "stale":
        uncertainty = "The last observation is too old to establish current health."
        action = "Refresh the source and verify its timestamp."
    elif item.signal == "unknown":
        uncertainty = "Missing, future-dated or inconclusive evidence prevents assessment."
        action = "Check source coverage and observation times."
    explanation = f"{target} assessment is {item.signal} ({item.source})."
    if item.signal in ("critical", "degraded"):
        if item.metric:
            explanation = f"{target} reached the {item.signal} utilization band."
        elif item.source == "monitor":
            explanation = "The latest application check reported failure."
        elif item.source == "telemetry":
            explanation = "The last metrics status check could not confirm connectivity."
        elif item.source == "discovery":
            explanation = "The latest provider run did not complete successfully."
        elif item.source == "kubernetes" and item.kind == "compute_node":
            explanation = "The latest node snapshot reports Ready as false."
        elif item.source == "inventory" and item.signal == "critical":
            explanation = f"The latest observation reports this {target} offline."
    return Finding(
        id=uuid5(item.id, item.signal),
        resource=item.resource,
        evidence=item.id,
        severity={"critical": "critical", "unknown": "unknown"}.get(item.signal, "warning"),
        explanation=explanation,
        recommendation=action,
        uncertainty=uncertainty,
    )


def assess(items: list[Evidence], gaps: list[str], now: datetime, intent: Intent, limit: int):
    """Rank for the question, but assess all signals before applying the display limit."""
    priority = ["critical", "degraded", "stale", "unknown", "healthy"]
    ordered = sorted(
        items,
        key=lambda i: (
            intent == "workload" and i.kind != "workload",
            priority.index(i.signal),
            -i.observed_at.timestamp() if i.observed_at else 0,
            i.resource,
            i.id,
        ),
    )
    counts = Counter(i.signal for i in items)
    signals = set(counts)
    status = next((s for s in priority if s in signals), "insufficient")
    if status == "stale":
        status = "degraded"
    if status == "healthy" and gaps:
        status = "unknown"
    shown = ordered[:limit]
    findings = [finding(i) for i in shown if i.signal != "healthy"]
    count = len(items) - counts["healthy"]
    summary = f"{count} of {len(items)} signals need attention or verification."
    if not items:
        summary = "No evidence available."
    elif intent == "attention":
        summary = (
            f"{counts['critical']} critical and {counts['degraded']} degraded signals. "
            f"{counts['unknown'] + counts['stale']} need verification."
        )
    elif intent == "evidence":
        summary = f"Showing supporting records for {len(findings)} of {count} concerns."
    elif intent == "workload":
        rows = [i for i in items if i.kind == "workload"]
        summary = (
            f"{sum(i.signal != 'healthy' for i in rows)} of {len(rows)} workloads "
            "need attention or verification."
            if rows
            else "No workload evidence available."
        )
    return Assessment(
        collected_at=now,
        status=status,
        partial=bool(gaps or len(items) > limit or signals & {"stale", "unknown"}),
        gaps=sorted(set(gaps)),
        total=len(items),
        omitted=len(items) - len(shown),
        evidence=shown,
        findings=findings,
        summary=summary,
    )
