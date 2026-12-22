# Phase 20: Network Discovery

## Configuration and use

Open **Network Discovery**, add a friendly name and explicitly authorized
private IPv4 CIDR, then enable it. CIDRs normalize to network boundaries;
public, loopback, link-local, multicast and IPv6 targets are rejected. Each
range is limited to 256 addresses and overlapping configurations are rejected.
The default is no networks and no scheduled work. Manual **Scan now** requests
are authenticated through the existing Operations bearer token.
Deployment authorization is an additional gate: scans run only when an
enabled registered provider has an effective active discovery scope, and the
configured CIDR is contained by that scope's authorized networks. Existing
scope exclusions block any overlapping target. With no enabled active provider
or no authorized range, configuration remains reviewable but scans return a
forbidden response. The current built-in active scope is supplied by the
enabled neighbors provider and its `OPS_REVERSE_DNS_NETWORKS` configuration.

Discovery probes each usable address with one TCP connection attempt to fixed
port 443, at most 16 concurrently, with a 350 ms per-address timeout and a
15-second whole-scan deadline. It does not enumerate ports, send ICMP, inspect
credentials or use shell commands. A successful connection confirms
reachability. Explicit network failures are recorded as unreachable, while
timeouts remain unknown. A
neighbor-cache MAC observation without a successful TCP connection is unknown,
not confirmed reachable. A previously known device absent from a completed
scan becomes unknown; absence from ARP alone does not make it unreachable.
Observations older than two configured intervals (minimum one hour) are shown
as stale. Device identity prefers MAC; IP-only identity remains scoped to its
configured network. The first successful scan establishes the baseline; later
arrivals are flagged until acknowledged.

Enabled networks are scheduled after application startup at their configured
interval (minimum five minutes, maximum seven days). Schedule changes take
effect immediately. Shutdown cancels scheduler tasks and records cancelled
manual scan outcomes. A process-local lock prevents overlapping scans.

## Discovery and deployment limits

TCP reachability is a deliberately narrow signal: devices that do not accept
connections on port 443 can appear unreachable even when other services or
ICMP are available. Firewalls and host policy can also reject or silently drop
connections. ARP cache evidence supplements inventory but is not active
reachability evidence.

Container network namespaces usually expose only the container's routed view.
Bridge, overlay, CNI, VLAN and remote routed networks may block or route probes
without revealing link-layer identity. The feature does not request host
networking, privileges, Linux capabilities or Kubernetes permissions. An
operator must configure a range the deployment is authorized and technically
able to reach; detected connectivity does not grant authorization.

Demo mode rejects scans and does not schedule them. It does not run the active
probe function.

## Persistence, migration and troubleshooting

Network configuration, scan records, baseline state, inventory, timestamps and
acknowledgments are stored in the existing SQLite database through its
serialized transaction worker. Startup creates the additive
`network_discovery_state` table with `CREATE TABLE IF NOT EXISTS`; the existing
schema version and application inventory/dashboard records are unchanged. The
existing demo database marker keeps demo state isolated. SQLite transactions
serialize state writes across requests.

Check the scan result and sanitized error first. Timeouts may mean a large
range or filtered connections. A zero-result scan can be a valid result. DNS
names and MAC addresses remain unknown when no source provides them. No scan
needs root or raw sockets.

## Release notes

- Added bounded active TCP reachability, scheduled scans, SQLite-backed device
  lifecycle and acknowledgment, dashboard counts, and mocked backend plus
  Playwright test source.
- No new dependencies.
