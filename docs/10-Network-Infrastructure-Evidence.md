# Phase 10 — Network Infrastructure Evidence

## Ledger

09C–F merged in #109 at `417dd76` with matching trees and both
push checks green. Phase 09 uses a shared HTTP health contract.
#110 (phase10-ac) covers management read contracts. Vendor-specific
pfSense and Omada reads remain incomplete. Topology and dashboard
acceptance follow separately.

## Explicit targets only

Leave OPS_NETWORK_MANAGEMENT_FILE unset to disable. Demo ignores
the file. To enable manual reads supply an absolute path to a private
JSON array with at most 32 unique entries. Public aliases and generation
IDs use lowercase letters, digits, hyphens and underscores starting
with a letter. Restart after changes. Rotate generation on replacement.

```json
[
  {"alias":"edge","role":"router","generation":"first",
   "adapter":"routeros","endpoint":"https://<approved-host>",
   "private_file":"<absolute-header-path>"},
  {"alias":"access","role":"switch","generation":"initial",
   "adapter":"snmpv3","endpoint":"<authorized-unicast-ip>",
   "indexes":[1],"private_file":"<absolute-credential-path>"}
]
```

Use only authorized unicast addresses and trusted DNS. Roles include
firewall and access-point. Credentials must be restricted external
files. Use read-only permissions enforced on the device. No discovery
provider adds a target. Authenticated GET /api/v1/network/management
reads the latest in-process samples. Only an empty authenticated
backend POST /api/v1/network/management/{alias}/refresh initiates
a read. No browser proxy write, redirects, walks or commands. Four
concurrent aliases, one request per alias at a time, five seconds,
256 interfaces, 256 KiB JSON. Restart clears samples and rate baselines.

- [RouterOS REST](https://help.mikrotik.com/docs/spaces/ROS/pages/47579162/REST%20API)
  uses verified HTTPS GET /rest/interface and a complete Basic header
  file. Only reviewed names, states and counters are retained.
- SNMPv3 uses PySNMP and cryptography for SHA-256 authentication and
  AES-128 privacy. Supply a private JSON object with user, auth and
  privacy strings. Permit only [IF-MIB](https://www.rfc-editor.org/info/rfc2863/)
  GETs on UDP 161. At most 16 explicit indexes, 11 fields each,
  8192-byte advertised message size and no transport retry.
- For [pfSense](https://docs.netgate.com/pfsense/en/latest/services/snmp.html)
  and [Omada](https://www.tp-link.com/support/), no installed firmware,
  API version or delegated read scope was verified. The pfsense and
  omada contracts return unsupported, never read private_file and accept
  no endpoint. Future adapters must return the same Interface records
  within these limits. Use the snapshot adapter for offline exports.

For snapshot omit endpoint and point private_file to a reviewed
nonsecret JSON object with matching alias, generation, timezone-aware
observed_at and interfaces. Each entry requires a unique name. Optional
fields are index, admin, up, speed (bit/s), duplex, kind (physical,
virtual or unknown), rx and tx octets, rx_errors, tx_errors, rx_drops,
tx_drops, discontinuity, vlans, aggregate, lldp, gateways and routes.
Use public identifiers only. VLANs are device scoped. LLDP entries
are observations, including ambiguous ones. No physical link is
verified by shared addressing. Decreasing counters or changed identity
invalidate the affected rate. Confirm two successive reads against
device counters before relying on rates. No live acceptance performed.

## Network and topology

#110 merged as `99ba717` in #111. Both push checks passed and the
tested tree matched main. #112 remains open for pfSense and Omada.
#113 on phase10-df covers the dashboard and logical overview.

Choose Network or Topology and expand a managed device. Check source,
generation, age, interface state, counter rates and device-local VLANs.
Samples older than five minutes show stale. Multiple LLDP observations
on one interface show ambiguous. Use Metrics for Prometheus history.

Select a group in Logical overview to focus the existing graph or table.
Select again to collapse. Search and identity filters apply before
aggregation. Matching provider instances and interface scopes remain
separate even for identical prefixes. The overview shows the largest
128 groups and the existing graph limits detail to a page. Drag to pan,
zoom or fit the view. Inspect a relationship to see evidence, confidence
and provenance. Device identity does not establish physical cabling.

A synthetic in-memory run grouped 10000 memberships into 200 groups
in 12.6 ms excluding storage and rendering. Use OPS_CAPTURE_NETWORK
with the frontend test matching 'managed groups' for the width matrix.
