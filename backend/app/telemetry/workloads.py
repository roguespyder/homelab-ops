"""Use leaf container samples once at each independent scope."""

from collections import defaultdict

from .metrics import Match, Sample, Series


def summaries(rows, history=False):
    groups = defaultdict(list)
    for row in rows:
        match = row.match
        point = row.points[0]
        if not match.asset or not match.cluster or point.value is None:
            continue
        ns = row.labels["namespace"]
        for scope, asset, name in (
            ("pod", match.asset, row.labels["pod"]),
            ("controller", match.owner, match.owner_name),
            ("namespace", None, ns),
        ):
            if scope == "controller" and not asset:
                continue
            groups[row.source, match.cluster, scope, asset, name, ns, row.metric].append(point)
        if history or row.metric == "restarts":
            continue
        resource = "cpu" if row.metric == "container_cpu" else "memory"
        for suffix in ("requests", "limits"):
            raw = match.spec.get(suffix, {}).get(resource)
            if raw is None:
                continue
            amount = float(raw)
            for key, value in [
                (row.metric + "_" + suffix, amount),
                (row.metric + "_vs_" + suffix, 100 * point.value / amount if amount > 0 else None),
            ]:
                if value is not None:
                    yield row.model_copy(
                        update=dict(
                            metric=key,
                            points=[Sample(value=value, state="fresh", timestamp=point.timestamp)],
                        )
                    )
    for (source, cluster, scope, asset, name, ns, metric), points in groups.items():
        yield Series(
            source=source,
            metric=metric,
            match=Match(asset=asset, cluster=cluster, evidence="measured containers"),
            labels={
                "namespace": ns,
                "scope": scope,
                "resource": name,
                "coverage": str(len(points)),
            },
            points=[
                Sample(
                    value=sum(p.value for p in points),
                    state="fresh",
                    timestamp=min(p.timestamp for p in points),
                )
            ],
        )


def rollup_history(rows, cluster=False):
    """Join only equal evaluation timestamps, keeping gaps in coverage visible."""
    from .catalog import weighted

    frames = defaultdict(list)
    for row in rows:
        for point in row.points:
            if point.timestamp and point.value is not None:
                frames[point.timestamp].append(row.model_copy(update={"points": [point]}))
    combined = {}
    for stamp in sorted(frames):
        frame = frames[stamp]
        for series in weighted(frame) if cluster else summaries(frame, history=True):
            key = (
                series.source,
                series.match.cluster,
                series.match.asset,
                series.metric,
                series.labels["scope"],
                series.labels.get("namespace"),
            )
            if key in combined:
                combined[key].points.extend(series.points)
            else:
                combined[key] = series
    return list(combined.values())
