# Operator guide

This guide is for routine local or privately hosted evaluation. Start with
[installation](installation.md) for supported Compose and Helm setup. Keep the
application private, use read-only integration credentials and configure only
the integrations required for the task. No instructions here authorize live
network discovery or infrastructure changes.

## Start and stop the application

For local development, use `./run_backend.sh` and `./run_frontend.sh` in
separate terminals, or run `docker compose up --build` using the documented
Compose profile. Confirm the frontend loads and its API status indicator is
healthy. Stop local processes with Ctrl+C; stop Compose with
`docker compose down`. This does not delete named persistent volumes.

For Kubernetes evaluation, follow [Helm](helm.md) or [Fleet](installation.md)
with reviewed values. Do not apply example values to production. The packaged
backend uses a single SQLite writer; do not scale it to multiple replicas.

## Safe daily workflow

1. Open the dashboard and distinguish historical asset totals from latest
   provider evidence.
2. Review provider and integration status before requesting collection.
3. Request a discovery run only for an enabled provider and an approved scope.
   Repeating a run creates new observations and may update inventory history.
4. Inspect provenance and identity state before using an asset association.
5. Treat missing, invalid, stale and ambiguous measurements as different
   conditions; none means zero or healthy.
6. Use Assistant findings as evidence-linked guidance. Review any proposal and
   confirm only when its target and effect are understood.
7. Refresh the relevant page after a correction and confirm the new timestamp,
   provider state and evidence match expectations.

### Dashboard service launchpad

The dashboard is the default landing page. Use **Add service** to save a
browser bookmark. Entries are stored on the server and survive restarts when
SQLite persistence is configured. Search and category filters narrow the
launchpad. Favorite and pin cards directly; open the three-dot actions menu
to edit, hide, remove or reorder them. Choose an automatic or local icon,
custom initials or a small raster image you have permission to use. Collapse
the infrastructure summary to retain that preference for future visits.

Kubernetes cards use the latest inventory snapshot. By default, the launchpad
shows services with usable browser endpoints from Ingress routes, external
addresses, LoadBalancer addresses or supported NodePort addresses. ClusterIP
alone is not a browser endpoint. Use **Include internal services** to inspect
internal-only cards; this filter is temporary and does not save hidden
overrides. Ingress hostnames take precedence over equivalent inferred proxy IP
links. Endpoint reachability is unverified. Browser links open in a new
tab. Manual URLs do not grant the backend permission to probe destinations. Select an existing configured monitor alias to display its most recent availability evidence and timestamp.

The infrastructure health summary uses the latest stored Kubernetes snapshot.
The deployed chart defaults scheduled discovery off (`scheduling: false`),
and opening the dashboard does not trigger collection. Unless an operator
enables scheduled discovery and configures a Kubernetes provider interval, the
snapshot can remain unchanged until a manual collection. Health becomes stale
after 24 hours without a newer successful or partial collection; stale means
the evidence is old rather than a new health failure.


## Settings and Events

Settings currently manages optional Assistant provider selection and shows
integration status. Deployment policy, allowlists, credentials and network
policy remain authoritative. In demo mode these controls are read-only.
Events shows persisted discovery run outcomes only; it is not a general alert
or audit feed. Integrations shows redacted configured status and permits an
explicit bounded check. Use Settings for Assistant provider selection and the
configuration guides for deployment-managed endpoints and credentials. Broader
application requirements remain open under issue #138.

## Logs and reports

- Local launcher output is in the terminal that started the process.
- Validation logs default to `$HOME/logs/roguespyder-ops`; set
  `RS_VALIDATION_LOG_DIR` to use another private directory outside the checkout.
- Compose logs can be read with `docker compose logs --since=15m backend frontend`.
- In Kubernetes, inspect pod readiness and container logs with read-only
  `kubectl get` and `kubectl logs` commands in the authorized namespace.
- Discovery run details and provider status are available in the UI/API and
  SQLite-backed history. Do not expose logs or database files publicly.

Do not paste tokens, environment dumps, kubeconfig contents or raw sensitive
observations into tickets. Use the synthetic validation output when asking for
help unless actual evidence has been sanitized and approved for sharing.
