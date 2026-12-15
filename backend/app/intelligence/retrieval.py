"""Project bounded, citable facts from the same sources used by the operations views."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from heapq import nlargest
from itertools import islice
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field

from app.domain.base import DomainModel, utc_now
from app.intelligence.evidence import contains_secret
from app.intelligence.privacy import safe_text
from app.inventory.applications import configured
from app.inventory.compute import latest
from app.inventory.kube_health import FRESHNESS, assess
from app.inventory.network import build
from app.inventory.resources import snapshots
from app.telemetry.catalog import CATALOG, GROUPS

type Topic = Literal["assets", "kubernetes", "compute", "alerts", "discovery", "evidence"]


class Reference(DomainModel):
    id: UUID
    label: str
    source: str
    observed_at: datetime | None
    freshness: Literal["current", "historical", "unavailable"]
    facts: list[str] = Field(max_length=8)
    record: UUID | None = None
    run: UUID | None = None
    href: str | None = None


def reference(
    state,
    now,
    key,
    label,
    source,
    stamp,
    facts,
    *,
    historical=False,
    live=False,
    record=None,
    run=None,
    href=None,
):
    """Keep only reviewed fields and stable application-generated route references."""
    window = timedelta(minutes=5) if live else FRESHNESS
    freshness = (
        "unavailable"
        if stamp is None or stamp > now
        else "historical"
        if historical or now - stamp >= window
        else "current"
    )

    def clean(value):
        return safe_text(str(value), state)[:160]

    return Reference(
        id=key,
        label=clean(label) or "Recorded evidence",
        source=clean(source),
        observed_at=stamp,
        freshness=freshness,
        facts=[clean(x) for x in islice(facts, 8)],
        record=record,
        run=run,
        href=href,
    )


def stable(*parts):
    return uuid5(NAMESPACE_URL, repr(parts))


COMMON_WORDS = frozenset(
    "about and are can could did does for from had has have how into is it its of on or "
    "should that the them there these they this to was were what when where which who why "
    "will with would you".split()
)


def words(text):
    return set(re.findall(r"[\w.-]{2,100}", text.casefold())) - COMMON_WORDS


def select(rows: Iterable, key, limit):
    return nlargest(limit, rows, key=key)


def catalog_entries(repo, state, question, topic, limit, asset_id):
    catalog = repo.cached(state.catalog)
    terms = words(question)
    question = question.casefold()
    return select(
        (
            e
            for key, e in catalog.items()
            if (asset_id is None or key == asset_id)
            and (topic != "kubernetes" or e.kubernetes)
            and (topic != "compute" or e.asset.asset_type == "compute_node")
            and (
                topic != "assets"
                or asset_id is not None
                or not question
                or e.matches(question.strip().casefold())
                or bool(terms & words(e.preview["display_name"]))
            )
            and not contains_secret(e.asset.attributes)
        ),
        lambda e: (
            str(e.asset.id) in question or e.preview["display_name"].casefold() in question,
            len(
                terms
                & words(
                    f"{e.preview['display_name']} {e.asset.name} "
                    f"{e.asset.asset_type.value.replace('_', ' ')}"
                )
            ),
            e.asset.last_seen,
        ),
        limit,
    )


def inventory(repo, state, now, question, topic, limit, asset_id):
    entries = catalog_entries(repo, state, question, topic, limit, asset_id)
    if not entries:
        return []
    heads = repo.snapshot_heads()
    kube, _, _ = repo.cached(snapshots) if any(e.kubernetes for e in entries) else ([], {}, {})
    keys = {e.asset.id for e in entries}
    resources = {r["asset_id"]: r for r in kube if r["asset_id"] in keys}
    nodes = {}
    membership = {}
    if any(e.kubernetes and e.asset.asset_type in ("compute_node", "cluster") for e in entries):
        roots, snapshot_nodes = repo.cached(latest)
        nodes = {n.observation: n for n in snapshot_nodes if n.asset_id in keys}
        membership = {root.id: root.name for root in roots.values()}
    rows = []
    for entry in entries:
        asset = entry.asset
        label = entry.preview["display_name"]
        path = "/assets/" + str(asset.id)
        observations = (
            entry.passive.history[:3] if entry.passive else repo.observations(asset.id, limit=3)
        )
        row = resources.get(asset.id)
        if row and not any(o.id == row["observation"] for o in observations):
            event = repo.observation(row["observation"])
            if event:
                observations.append(event)
        for index, obs in enumerate(observations or [None]):
            if obs and contains_secret(obs.attributes):
                continue
            current_kube = bool(obs and row and row["observation"] == obs.id)
            historical = bool(
                obs
                and (
                    (entry.passive and obs.id in entry.passive.historical_events)
                    or (
                        obs.discovery_run_id
                        and heads.get(
                            (obs.provider_id, obs.provider_instance_id), obs.discovery_run_id
                        )
                        != obs.discovery_run_id
                    )
                    or (
                        obs.provider_id == "kubernetes"
                        and asset.asset_type not in ("compute_node", "cluster")
                        and not current_kube
                    )
                    or (index and not current_kube)
                )
            )
            facts = [
                f"Type: {asset.asset_type.value.replace('_', ' ')}",
                f"Identity: {entry.preview['identity']}",
            ]
            if obs:
                facts.append(f"Observed status: {obs.status.value}")
            if entry.preview["possible_match"]:
                facts.append("Possible identity match remains unresolved")
            if obs and obs.provider_id == "kubernetes":
                facts.extend(kubernetes_facts(obs, row if current_kube else None, now))
                if node := nodes.get(obs.id):
                    facts.append(f"Machine reconciliation: {node.machine_status}")
                    if node.passive_candidates:
                        facts.append(
                            f"Unresolved passive candidates: {len(node.passive_candidates)}"
                        )
                    if node.membership:
                        facts.append(f"Recorded cluster membership: {node.cluster}")
                elif obs.id in membership:
                    facts.append("Current cluster snapshot")
            rows.append(
                reference(
                    state,
                    now,
                    obs.id if obs else stable(asset.id, "unobserved"),
                    label,
                    f"{obs.provider_id} / {obs.provider_instance_id}" if obs else "Inventory",
                    obs.observed_at if obs else None,
                    facts,
                    historical=historical,
                    record=asset.id,
                    run=obs.discovery_run_id if obs else None,
                    href=path,
                )
            )
    return rows


def kubernetes_facts(obs, row, now):
    attrs = obs.attributes
    for key in ("kind", "namespace", "readiness"):
        if isinstance(attrs.get(key), str):
            yield f"{key.capitalize()}: {attrs[key]}"
    roles = attrs.get("roles")
    if isinstance(roles, list):
        safe_roles = [
            role
            for role in islice(roles, 16)
            if isinstance(role, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", role)
        ]
        if safe_roles:
            yield "Roles: " + ", ".join(safe_roles)
    if row:
        yield f"Snapshot health: {assess(row['evidence'], row['observed_at'], now).status}"
    for key in ("capacity", "allocatable"):
        resources = attrs.get(key)
        if isinstance(resources, dict):
            fields = [
                f"{kind} {value}"
                for kind, value in islice(resources.items(), 64)
                if (kind in ("cpu", "memory", "ephemeral-storage") or kind.endswith("/gpu"))
                and isinstance(value, str)
                and re.fullmatch(
                    r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?(?:m|Ki|Mi|Gi|Ti|Pi|Ei)?", value
                )
            ]
            if fields:
                yield f"Advertised {key}: {', '.join(fields[:8])}"
    if row:
        for link in islice(row["links"] + row["incoming"] + row["unresolved"], 3):
            basis = link.get("basis", "unresolved")
            yield f"{link['reason']}: {link['kind']} {link['name']} ({basis})"


def topology(repo, state, now, question, limit):
    _, graph = repo.cached(build)
    heads = repo.snapshot_heads()
    terms = words(question)
    links = select(
        graph.links.values(),
        lambda link: (
            len(terms & words(f"{link.kind} {link.target} {link.via or ''} {link.scope}")),
            link.evidence[0].observed_at,
        ),
        limit,
    )
    for link in links:
        basis = link.evidence[0]
        yield reference(
            state,
            now,
            stable(
                "topology",
                basis.observation,
                link.kind,
                link.target,
                link.via,
                link.scope,
                link.table,
            ),
            f"{link.kind.capitalize()} {link.target}",
            f"{basis.provider} / {basis.instance}",
            basis.observed_at,
            [
                f"Scope: {link.scope}",
                f"Basis: {link.certainty}",
                *(f"Related prefix or gateway: {link.via}" for _ in (None,) if link.via),
                *(f"Identity: {link.identity}" for _ in (None,) if link.identity),
            ],
            historical=any(
                (item.run and heads.get((item.provider, item.instance), item.run) != item.run)
                or now - item.observed_at >= FRESHNESS
                for item in link.evidence
            ),
            record=basis.observation,
            run=basis.run,
        )


def runs(repo, state, now, limit=12, run=None):
    rows = repo.recent_runs(limit, run=run)
    latest = set()
    for row in rows:
        key = row["discovery_run_id"]
        provider = (row["provider_id"], row["provider_instance_id"])
        preview = repo.run_observation_preview(key) if run is not None else []
        yield reference(
            state,
            now,
            key,
            f"Discovery · {provider[0]} / {provider[1]}",
            "Discovery history",
            row["completed_at"],
            [
                f"Run status: {row['status']}",
                f"Observations: {row['observation_count']}",
                f"Errors: {row['error_count']}",
                *(f"Sample observation {i}: {kind} · {status}" for i, kind, status in preview),
                *(f"{k.capitalize()}: {v}" for k, v in (row["reconciliation"] or {}).items()),
            ],
            historical=provider in latest or row["superseded"],
            run=key,
            href=f"/history/{key}",
        )
        latest.add(provider)


def measurements(state, now, labels):
    for (source, metric), (_, readings) in state.telemetry_cache.readings.items():
        for series, asset, point in islice(readings, 256):
            try:
                asset = UUID(str(asset)) if asset else None
            except ValueError:
                asset = None
            stamp = datetime.fromtimestamp(point.timestamp, UTC) if point.timestamp else None
            unit = CATALOG[metric].unit
            name = metric.replace("_", " ").capitalize()
            if metric in GROUPS["gpu"]:
                name = "GPU " + name.lower()
            yield reference(
                state,
                now,
                stable(series, metric, stamp),
                f"{labels.get(asset, 'Unmatched series')} · {name}",
                f"Prometheus / {source}",
                stamp,
                [
                    f"{name}: {point.value:g} {unit}"
                    if point.value is not None
                    else "Measurement unavailable"
                ],
                live=True,
                historical=point.state != "fresh",
                record=asset or series,
                href=f"/assets/{asset}" if asset in labels else None,
            )


def alert_evidence(state, now):
    for source, (stamp, alerts) in state.telemetry_cache.alerts.items():
        for item in alerts:
            if item["state"] != "active":
                continue
            yield reference(
                state,
                now,
                stable(source, item["key"]),
                item["name"],
                f"Alertmanager / {source}",
                stamp,
                [
                    f"Reported state: {item['state']}",
                    f"Severity: {item['severity']}",
                    f"Starts at: {item['start'] or 'unavailable'}",
                ],
                live=True,
            )


async def retrieve(state, question, *, topic: Topic = "evidence", asset_id=None, run=None):
    now = utc_now()
    store = state.discovery.store
    limit = min(state.settings.intelligence_max_evidence_items, 36)
    rows = []
    gaps = []

    async def read(collect, gap):
        try:
            rows.extend(await store.transact(lambda repo: list(collect(repo))))
        except Exception:
            gaps.append(gap)

    compute_question = bool(
        re.search(r"\b(compute|nodes?|cpu|memory|biggest|capacity)\b", question, re.I)
    )
    if topic == "evidence" and compute_question and asset_id is None:
        await read(
            lambda r: inventory(r, state, now, "", "compute", min(limit, 100), None),
            "Compute inventory unavailable",
        )
        # A node's current reconciled Kubernetes record is authoritative here;
        # omit older sightings and retain one record per asset.
        current = {}
        for row in rows:
            if row.freshness == "current":
                current.setdefault(row.record or row.id, row)
        rows = list(current.values())
    elif topic in ("evidence", "assets", "kubernetes"):
        await read(
            lambda r: inventory(r, state, now, question, topic, min(limit, 20), asset_id),
            "Inventory or Kubernetes snapshot unavailable",
        )
    if topic == "evidence" and asset_id is not None:
        labels = {ref.record: ref.label for ref in rows if ref.href}
        rows.extend(
            islice(
                (ref for ref in measurements(state, now, labels) if ref.record == asset_id), limit
            )
        )
    if topic == "evidence" and asset_id is None:
        await read(
            lambda r: topology(r, state, now, question, min(12, limit)), "Topology unavailable"
        )
        labels = {r.record: r.label for r in rows if r.href and r.href.startswith("/assets/")}
        rows.extend(
            select(
                measurements(state, now, labels),
                lambda r: len(words(question) & words(r.label)),
                min(24, limit),
            )
        )
        if not state.telemetry_cache.readings:
            gaps.append("No recent Prometheus measurements in the dashboard cache")
        for app in islice(configured(state.monitor, now), 16):
            rows.append(
                reference(
                    state,
                    now,
                    stable(app["key"], app["generation"], app["observed"]),
                    app["name"],
                    "Application monitor",
                    app["observed"],
                    [
                        f"Availability: {app['availability']}",
                        f"Health: {app['health']}",
                        *(f"{x['reason']}: {x['name']} ({x['basis']})" for x in app["links"][:3]),
                    ],
                    live=True,
                )
            )
    if topic == "discovery" and run and (status := state.discovery.status(run)):
        rows.append(
            reference(
                state,
                now,
                run,
                "Discovery execution",
                "Discovery scheduler",
                None,
                [f"Run status: {status}"],
                run=run,
            )
        )
    if topic == "discovery" or (topic == "evidence" and asset_id is None):
        await read(
            lambda r: runs(r, state, now, min(limit, 12), run), "Discovery history unavailable"
        )
    if topic == "alerts" or (topic == "evidence" and asset_id is None):
        rows.extend(islice(alert_evidence(state, now), limit))
        if not state.telemetry_cache.alerts:
            gaps.append("No Alertmanager samples in the dashboard cache")
    terms = words(question)
    ordered = select(
        {r.id: r for r in rows}.values(),
        lambda r: (
            len(terms & words(" ".join([r.label, r.source, *r.facts]))),
            r.freshness
            == (
                "historical"
                if terms & {"history", "historical", "yesterday", "previous"}
                else "current"
            ),
            r.observed_at or datetime.min.replace(tzinfo=UTC),
        ),
        limit,
    )
    if not ordered:
        gaps.append("No matching recorded evidence")
    return ordered, gaps
