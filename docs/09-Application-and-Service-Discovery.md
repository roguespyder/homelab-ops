# Phase 09 — Application and Service Discovery

## Delivery ledger

Phase 08R closed after #105 merged at `09e9099` with identical trees
and both push workflows green. [Live revalidation](08-Telemetry-and-Observability.md)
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

## Application inventory and health adapters

09A–B merged in #107 at `7a2c9dd` with matching trees and both push
workflows green. Track 09C–F in #108 on phase09-cf.

For a configured service without an HTTP health interface omit url,
set application and choose a product such as postgresql or database.
No database connection, port inference or data access occurs. This
also works for services with independent passive evidence.

The shared HTTP status adapter supports grafana, n8n, ollama,
prometheus, alertmanager, http and other product labels. Labels are
operator declarations. They never select a path, enable a probe or
assert product compatibility. Review the deployed version's health
contract. Only for a dedicated, individually authorized GET resource
whose status represents health, add `"health_get": true`. This changes
the manual check method from HEAD to GET. No response body is consumed.
An expected 2xx means healthy, 5xx unhealthy, other responses unknown.
The adapter does not interpret JSON, examine models or read dashboards.
For HTTPS only, authorization_file may be an absolute restricted path
containing a complete Basic or Bearer header value. Grant only read
access to that resource. Protect trusted DNS and keep credentials
external. Status-based availability and health expire after five minutes.

Open Applications or read authenticated GET /api/v1/inventory/applications
to inspect configured instances, dependency arrows, last successful
check, certificate dates and sample history. Browser reads cannot start
checks. Kubernetes projections use the existing snapshot, assessment,
UID and relationship rules. The summary shows up to 2000 Kubernetes
entries and 32 relationship previews per entry. Use the existing
Kubernetes table and asset history for deeper inspection. Prometheus
target evidence remains in Metrics and Blackbox history in Applications.
Compare sources independently. Shared names do not join services.

For offline reproduction run the [validation suite](development.md#validation)
and the frontend test matching 'application inventory filters' with
OPS_CAPTURE_APPS set to an external screenshot directory. For operator
acceptance compare configured aliases and generations, verify manual
availability checks only on authorized endpoints and compare Kubernetes
readiness independently. No deployment has been performed.
