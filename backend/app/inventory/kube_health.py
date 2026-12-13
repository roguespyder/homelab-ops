"""Read-only assessments. Cached facts never contain wall-clock decisions."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from app.discovery.providers.kube_resources import PATHS

Status = Literal["healthy", "degraded", "unhealthy", "unknown", "stale"]
FRESHNESS = timedelta(days=1)


class Assessment(BaseModel):
    status: Status
    reason: str


def assess(evidence, observed_at, now=None):
    status, reason = evidence
    if observed_at and (now or datetime.now(UTC)) - observed_at >= FRESHNESS:
        return Assessment(
            status="stale", reason=f"At least 24 hours old. Last assessment ({status}) — {reason}"
        )
    return Assessment(status=status, reason=reason)


def cluster(obs, members):
    if not obs:
        return "unknown", "No snapshot"
    a = obs.attributes
    if not obs.asset_id:
        return "unknown", "Cluster identity unresolved"
    ready = sum(n.readiness == "ready" for n in members)
    summary = f"{ready} of {len(members)} observed nodes ready"
    if (
        not a.get("nodes_complete")
        or any(a.get("collections", {}).get(k) != "complete" for k in PATHS)
        or a.get("partial")
    ):
        return "degraded", f"Incomplete snapshot. {summary}"
    if not members or all(n.readiness == "unknown" for n in members):
        return "unknown", "No conclusive node conditions"
    if all(n.readiness == "not_ready" for n in members):
        return "unhealthy", summary
    return ("healthy" if ready == len(members) else "degraded"), summary


def node(row):
    return {
        "ready": ("healthy", "Node Ready is true"),
        "not_ready": ("unhealthy", "Node Ready is false"),
        "unknown": ("unknown", "Node Ready is missing or inconclusive"),
    }[row.readiness]


def container(slot, phase):
    runtime = slot["runtime"]
    if not runtime:
        return "unknown", "No container status"
    state = runtime["state"]
    if state == "terminated":
        code = runtime.get("exit_code")
        if code == 0 or (code is None and phase == "Succeeded"):
            return "healthy", "Completed successfully"
        if code is not None:
            return "unhealthy", f"Exited with code {code}"
        return "unknown", "Exit status unavailable"
    if runtime.get("waiting_reason"):
        return "unhealthy", runtime["waiting_reason"]
    if state == "waiting":
        return "degraded", "Waiting to start"
    if state != "running":
        return "unknown", "Runtime state unknown"
    if runtime["ready"] is False and slot["role"] == "regular":
        return "degraded", "Running but not ready"
    if runtime["restarts"]:
        return "degraded", f"{runtime['restarts']} recorded restarts"
    if runtime["ready"] is None and slot["role"] == "regular":
        return "unknown", "Readiness unavailable"
    return "healthy", "Running"


def endpoints(items):
    ready = sum(e["ready"] is True for e in items)
    summary = f"{ready} of {len(items)} endpoints ready"
    if not items or all(e["ready"] is None for e in items):
        return "unknown", "No endpoint readiness evidence"
    if ready == len(items):
        return "healthy", summary
    if ready or any(e["ready"] is None for e in items):
        return "degraded", summary
    return "unhealthy", summary


def resource(a, slices, coverage):
    kind, phase = a["kind"], a["health"]
    if (kind, phase) in {
        ("Job", "Failed"),
        ("Pod", "Failed"),
        ("PersistentVolume", "Failed"),
        ("PersistentVolumeClaim", "Lost"),
    }:
        return "unhealthy", f"{kind} {phase}"
    if (kind, phase) in {
        ("Pod", "Succeeded"),
        ("Job", "Complete"),
        ("Job", "Suspended"),
        ("CronJob", "Suspended"),
    }:
        return "healthy", f"{kind} {phase}"
    if a.get("terminating"):
        return "unknown", "Deletion in progress"
    if kind == "Pod":
        conditions = a["conditions"]
        if conditions.get("PodScheduled") == "False":
            return "unhealthy", "PodScheduled is false"
        degraded = None
        for slot in a["containers"]:
            status, reason = container(slot, phase)
            if slot["role"] != "ephemeral" and status == "unhealthy":
                return status, f"{slot['name']} — {reason}"
            if slot["role"] == "regular" and status == "degraded":
                degraded = f"{slot['name']} — {reason}"
        if degraded:
            return "degraded", degraded
        if phase == "Pending" or "False" in conditions.values():
            return "degraded", f"{phase}, Ready {a['readiness']}"
        if phase == "Running" and a["readiness"] == "True":
            restarts = sum(
                (c["runtime"] or {}).get("restarts") or 0
                for c in a["containers"]
                if c["role"] != "ephemeral"
            )
            if restarts:
                return "degraded", f"Ready with {restarts} recorded restarts"
            return "healthy", "Running and ready"
    elif "desired" in a:
        desired, ready = a["desired"], a["ready"]
        if desired == 0:
            if a["current"] or ready:
                return "degraded", "Scaling down to zero"
            return "healthy", "No replicas requested"
        if desired is not None:
            for key in ("ready", "available", "current"):
                value = a[key]
                if value is not None and value < desired:
                    return (
                        "degraded" if value else "unhealthy"
                    ), f"{value} of {desired} replicas {key}"
            if ready is not None:
                return "healthy", f"{ready} ready for {desired} requested"
    elif kind == "EndpointSlice":
        return endpoints(a["endpoints"])
    elif kind == "Service":
        if phase == "ExternalName":
            return "unknown", "External name has no local readiness"
        if coverage.get("EndpointSlice") != "complete":
            return "unknown", "Incomplete EndpointSlice collection"
        if a.get("selector") and not any(s["endpoints"] for s in slices):
            return "degraded", "No matching endpoints observed"
        return endpoints([e for s in slices for e in s["endpoints"]])
    elif kind == "PersistentVolumeClaim" and phase == "Pending":
        return "degraded", "Claim unbound, possibly awaiting a consumer"
    elif kind == "Job" and a.get("parallelism") == 0:
        return "healthy", "Job paused"
    elif (kind, phase) in {
        ("PersistentVolume", "Bound"),
        ("PersistentVolume", "Available"),
        ("PersistentVolumeClaim", "Bound"),
        ("Namespace", "Active"),
        ("Job", "Active"),
        ("CronJob", "Scheduled"),
    }:
        return "healthy", f"{kind} {phase}"
    elif kind == "PersistentVolume" and phase == "Released":
        return "unknown", "Released, awaiting reclamation"
    return "unknown", f"{kind} {phase} — insufficient health evidence"


def evaluate(row, slices, coverage):
    if not row["asset_id"]:
        return "unknown", "Resource identity unresolved"
    if row["waiting_for_consumer"]:
        return "unknown", "Delayed binding, no consumer pod observed"
    missing = [ref for ref in row["unresolved"] if ref["kind"] != "Namespace"]
    status, reason = resource(row["facts"], slices, coverage)
    if (
        missing
        and status not in ("unhealthy", "degraded")
        and row["health"] not in ("Complete", "Succeeded", "Suspended")
        and row["facts"].get("desired") != 0
    ):
        ref = missing[0]
        status = "degraded" if ref["complete"] else "unknown"
        reason = f"Unresolved {ref['kind']} ({ref['reason']}) — " + (
            "missing or conflicting" if ref["complete"] else "incomplete collection"
        )
    return status, reason
