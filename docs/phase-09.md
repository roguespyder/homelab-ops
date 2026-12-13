# Application and service discovery

## Delivery ledger

Phase 08R closed after #105 merged at `09e9099` with identical trees
and both push workflows green. [Live revalidation](phase-08R.md)
remains outstanding. 09A–B is tracked in #106 on phase09-ab.
Next are product adapters, inventory views and acceptance.

## Authorized observations

Use the [manual endpoint procedure](architecture/api.md#optional-endpoint-health).
A URL string remains supported. For an individual approved HTTP health
resource the private file can instead contain an object like this.

```json
{
  "api-test": {
    "url": "https://<approved-host>/<health-path>",
    "expected_status": 204,
    "application": "api",
    "product": "http",
    "environment": "test",
    "generation": "revision-a",
    "owner": "platform",
    "dependencies": ["store-test"]
  }
}
```

Use public display identifiers only, following the alias syntax. Change
generation after replacement. Exact expected status overrides the 2xx
default. A successful response establishes availability under that rule.
Health remains unknown without separate evidence. Dependency aliases are
explicit. Missing targets remain unresolved and self-references conflict.
No shared name, port, namespace or scrape result establishes a dependency.

When available the monitor records the actual connected IP for the
configured destination and verified HTTPS certificate dates and filtered
common names. The peer is one resolution outcome, never a list of DNS
records or a future target. Failures expose fixed categories. Up to 64
samples per alias remain in process until restart. Historical inventory
continues to use existing discovery observations. Demo ignores this file.
