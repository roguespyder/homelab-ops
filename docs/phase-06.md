# Phase 06 — Passive network evidence

Manual Linux snapshots feed durable observations and reconciliation.
Overview, Network and Topology present scoped candidates separately
from Assets. Review the [logical relationships](architecture/api.md#logical-topology)
and [projection limits](architecture/persistence.md#network-evidence)
before interpreting historical results. Configured endpoint checks remain
manual and independent. See [operator launchers](development.md#operator-launchers)
for read-only inspection.

The integration acceptance uses [synthetic fixtures](../backend/tests/passive_fixture.py).
Mocked interface, route and neighbor reads cover multiple links, address
reuse, scoped IPv6, gateways and non-device evidence. Replaying a snapshot
leaves six candidates including two ambiguous claims and zero verified
assets in the passive test. Chromium adds these fixtures to a temporary
simulation database only during testing. It checks six stable demo assets,
restart, history, filtering and graph and table interaction across screen
sizes. No live Orion collection is part of automated acceptance.

The cache avoids repeated history decoding. One local in-memory measurement
with 2,000 sightings and 200 candidates took about 205 ms to build and
0.21 ms per cached count transaction over 100 reads before final UI
integration. This excludes HTTP, sorting and serialization. The regression
checks traversal counts rather than timing. Consider a durable incremental
projection if cold rebuilds approach the dashboard read timeout.

Deferred work includes physical topology, path verification, active
enumeration, automatic target selection, distributed collectors, retention
policy and persistent endpoint trends. Phase 07 can build an optional
read-only Kubernetes provider using the existing [discovery contracts](architecture/discovery.md).
No cluster integration or deployment is required for Phase 06.
