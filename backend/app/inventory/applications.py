"""Compose explicit application and snapshot evidence without network reads."""

from datetime import timedelta

from app.discovery.providers.applications import dependencies
from app.discovery.providers.kube_resources import APPLICATIONS
from app.domain.base import utc_now
from app.inventory.kube_health import assess
from app.inventory.resources import snapshots


def configured(monitor, now):
    for alias, app in monitor.applications.items():
        history = list(monitor.history[alias])
        sample = history[-1] if history else None
        stale = bool(sample and now - sample.checked_at >= timedelta(minutes=5))
        availability = "unconfigured" if alias not in monitor.latest else "unknown"
        health = "unknown"
        if sample:
            availability = "stale" if stale else "available" if sample.available else "unavailable"
            if monitor.health_resource(alias):
                health = (
                    "stale"
                    if stale
                    else "healthy"
                    if sample.available and sample.status and 200 <= sample.status < 300
                    else "unhealthy"
                    if sample.status and sample.status >= 500
                    else "unknown"
                )
        yield dict(
            key="configured/" + alias,
            name=app.application,
            instance=alias,
            environment=app.environment,
            product=app.product,
            owner=app.owner,
            generation=app.generation,
            source="configured",
            asset=None,
            health=health,
            availability=availability,
            observed=sample.checked_at if sample else None,
            success=next((s.checked_at for s in reversed(history) if s.available), None),
            history=history,
            links=[
                dict(name=d.target, reason="depends on", basis=d.confidence)
                for d in dependencies(app, monitor.applications)
            ],
        )


def kubernetes(repo, now):
    rows, _, _ = repo.cached(snapshots)
    for row in rows:
        if row["kind"] not in APPLICATIONS:
            continue
        status = assess(row["evidence"], row["observed_at"], now)
        links = [
            dict(
                name=x["kind"] + " " + x["name"],
                basis=x.get("basis", "unresolved"),
                reason=x["reason"],
                asset=x.get("asset_id"),
            )
            for x in (row["links"] + row["incoming"] + row["unresolved"])[:32]
        ]
        yield dict(
            key="kube/" + str(row["asset_id"] or row["observation"]),
            name=row["name"],
            instance=" / ".join(
                filter(None, [row["instance"], row["cluster"], row["namespace"], row["kind"]])
            ),
            source="kubernetes",
            asset=row["asset_id"],
            environment="unspecified",
            product="kubernetes",
            health=status.status,
            availability="unknown",
            observed=row["observed_at"],
            history=[],
            success=None,
            links=links,
        )


def inventory(repo, external):
    from itertools import islice

    rows = list(islice(kubernetes(repo, utc_now()), 2001))
    return dict(items=external + rows[:2000], partial=len(rows) > 2000)
