# Phase 08 operator guide

## Progress

08A (#80) implements source configuration and bounded reads. Track merge
and CI status on each linked issue. Next is 08B target inventory.

## Configuration

Leave OPS_TELEMETRY_FILE unset to disable integration. Demo ignores it.
Point it to a private JSON array outside Git and restart after changes.

```json
[{"id":"primary","name":"Primary","endpoint":"https://<approved-host>",
  "timeout":3,"authorization_file":"<private-header-file>","ca_file":"<CA-bundle>"}]
```

Use up to eight unique IDs. The two files are optional. Supply a complete
Bearer or Basic authorization value in a restricted file over verified
HTTPS only. Use trusted DNS, public display names and credential-free
base paths. Allow GET only on /api/v1/status/buildinfo, /api/v1/targets,
/api/v1/query and /api/v1/query_range. Deny writes and admin access.
No scheduled requests. Four shared slots, 0.1–15 seconds per admitted
read, 4 MiB per response, seven days, 301 steps, 2000 series and
60000 samples per query. Configure upstream query cost limits too.

## Target evidence

08A merged in #81. 08B (#82) reads up to 10000 active and dropped
targets combined per source. Exporter hints use job, component, app and
exporter labels. Unrecognized targets remain Other. Only public identifiers
belong in reviewed labels. Raw scrape errors and scrape URLs are withheld.
No endpoint becomes an asset or a destination. Next is 08C correlation.
