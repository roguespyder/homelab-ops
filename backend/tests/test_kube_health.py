from datetime import UTC, datetime, timedelta

import pytest

from app.inventory.kube_health import assess, container, endpoints, resource


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        (dict(kind="Job", health="Complete"), "healthy"),
        (dict(kind="Job", health="Failed"), "unhealthy"),
        (dict(kind="Job", health="Suspended"), "healthy"),
        (dict(kind="CronJob", health="Scheduled"), "healthy"),
        (dict(kind="Pod", health="Succeeded"), "healthy"),
        (dict(kind="Pod", health="Pending", conditions={"PodScheduled": "False"}), "unhealthy"),
        (dict(kind="Deployment", health="Unknown", current=0, desired=0, ready=None), "healthy"),
        (dict(kind="Deployment", health="Reconciling", desired=2, ready=0), "unhealthy"),
        (dict(kind="ReplicaSet", health="Reconciling", desired=2, ready=1), "degraded"),
        (dict(kind="PersistentVolumeClaim", health="Pending"), "degraded"),
        (dict(kind="PersistentVolume", health="Available"), "healthy"),
        (dict(kind="Service", health="ClusterIP", selector=True), "unknown"),
    ],
)
def test_assessment(facts, expected):
    status, reason = resource(facts, [], {})
    assert status == expected and reason


def test_stale_boundary():
    now = datetime.now(UTC)
    evidence = ("healthy", "Ready")
    assert assess(evidence, now - timedelta(hours=23), now).status == "healthy"
    stale = assess(evidence, now - timedelta(hours=24), now)
    assert stale.status == "stale" and "Ready" in stale.reason


def test_endpoints():
    assert endpoints([])[0] == "unknown"
    assert endpoints([dict(ready=False)])[0] == "unhealthy"
    assert endpoints([dict(ready=True), dict(ready=None)])[0] == "degraded"


def test_slots():
    runtime = dict(state="terminated", exit_code=0)
    assert container(dict(role="init", runtime=runtime), "Running")[0] == "healthy"
    runtime.update(state="running", ready=True, restarts=4)
    assert container(dict(role="regular", runtime=runtime), "Running") == (
        "healthy",
        "Running",
    )


def test_ready_pod_remains_healthy_with_restart_history():
    facts = dict(
        kind="Pod",
        health="Running",
        readiness="True",
        conditions={},
        containers=[
            dict(
                name="app",
                role="regular",
                runtime=dict(state="running", ready=True, restarts=4),
            )
        ],
    )
    assert resource(facts, [], {}) == ("healthy", "Running and ready")
