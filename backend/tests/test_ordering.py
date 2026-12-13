from datetime import datetime
from types import SimpleNamespace

from app.api.v1.compute import node_value, resource_value, restart_count
from app.ordering import address, natural, order


def test_family_and_ip_order():
    values = ["2001:db8::10", "192.0.2.10", "2001:db8::2", "192.0.2.2"]
    assert sorted(values, key=address) == [values[i] for i in [3, 1, 2, 0]]


def test_natural_numeric_null_and_tie_order():
    assert sorted(["pod10", "Pod2"], key=natural) == ["Pod2", "pod10"]
    rows = [(4, None), (3, "2"), (2, "10"), (1, "2")]
    for direction, ids in [("desc", [2, 1, 3, 4]), ("asc", [1, 3, 2, 4])]:
        order(
            rows,
            lambda r: node_value(SimpleNamespace(capacity={"cpu": r[1]} if r[1] else {}), "cpu"),
            lambda r: r[0],
            direction,
        )
        assert [r[0] for r in rows] == ids


def test_age_and_observation_instants():
    times = ["2026-04-05T05:00:00+06:00", "2026-04-05T01:00:00Z"]
    rows = [{"facts": {"created": t}, "observed_at": datetime.fromisoformat(t)} for t in times]
    for field in ("age", "observed_at"):
        order(rows, lambda r: resource_value(r, field), lambda r: r["observed_at"], "asc")
        assert rows[0]["facts"]["created"] == times[int(field == "age")]


def test_partial_restarts():
    slots = [{"runtime": {"restarts": 2}}, {"runtime": {"restarts": 10}}]
    assert restart_count({"containers": slots}) == 12
    assert restart_count({"containers": [*slots, {"runtime": None}]}) is None


def test_fractional_storage_order():
    assert resource_value({"facts": {"capacity_bytes": "2.9"}}, "capacity_bytes") > resource_value(
        {"facts": {"capacity_bytes": "2.10"}}, "capacity_bytes"
    )
