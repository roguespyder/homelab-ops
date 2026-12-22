# Phase 20: Network Discovery

## Architecture and operation

Network Discovery is a separately authorized feature under the existing
bearer-token protected `/api/v1/network-discovery` routes. Configuration,
inventory, baseline markers and scan records are persisted in a sidecar JSON
file next to the configured SQLite database. With in-memory database
configuration, the sidecar is also in memory. Demo mode cannot invoke discovery
and does not write or load deployment inventory.

Add an explicitly authorized private IPv4 range in **Network Discovery**, then
enable it and choose **Scan now**. CIDRs are normalized; ranges are limited to
256 addresses and overlapping configuration is rejected. Automatic discovery
is not started. A scan reads `/proc/net/arp`, bounded to 20 seconds, and may
perform bounded reverse DNS lookup for missing hostnames. No packets are sent.
Only neighbor-cache entries within the selected CIDR are recorded. The first
scan is the reviewable baseline; later observations are marked as arrivals.
MAC addresses are preferred for identity, while IP-only observations stay
scoped to the configured network. Acknowledgment persists across later scans.

The mechanism sees only devices that generated kernel neighbor-cache evidence.
It does not actively determine whether every configured address is reachable.
Linux ARP cache access is IPv4-only and may be unavailable in restricted
containers. Routed networks, Kubernetes overlays, CNI boundaries and remote
subnets generally expose only local kernel neighbor state, not a complete
inventory. No privileged container, host network, extra Linux capability or
Kubernetes RBAC is needed. Failures are recorded without exposing raw system
output.

## Security boundaries

Only private IPv4 CIDRs of at most 256 addresses are accepted. Public,
loopback, link-local and IPv6 ranges are rejected. Authentication uses the
existing operations token. Demo mode is isolated. Discovery runs are
serialized and bounded; scan frequency configuration has a five-minute
minimum, although automatic scheduling is not yet wired. Configure only
networks for which the operator has explicit authorization.

## Persistence and troubleshooting

No SQLite schema migration is required: network state is stored in a separate
sidecar. Protect its file and parent directory like the inventory database.
Check backend access to `/proc/net/arp` when scans fail; an empty neighbor table
is a valid successful scan with zero observations. Missing DNS names and MAC
addresses remain unknown. Restart preserves network configuration, devices,
scan history and acknowledgment state when a database path is configured.

## Release notes

- Added authenticated network configuration, bounded neighbor-cache scans,
  durable device inventory, baseline/new-device acknowledgment and an operator
  interface.
- No new dependencies.
