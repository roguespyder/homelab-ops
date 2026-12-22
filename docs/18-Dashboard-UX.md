# Phase 18 — Dashboard and UX

The launchpad provides manual bookmarks, browser-ready passive Kubernetes
service cards, an optional internal-services filter, persistent presentation overrides, search, categories, favorites, pins and
ordering. Discovered endpoint overrides are stored separately from the current endpoint evidence, so changes to an inferred URL do not replace operator preferences. HTTP port names and API route hints distinguish conventional browser and API endpoints. The authenticated browser proxy restricts dashboard writes and the
backend stores data separately from the reconciled inventory.

See the [operator guide](operator-guide.md#dashboard-service-launchpad) and
[frontend architecture](architecture/frontend.md#dashboard-launchpad).
Gateway API discovery requires provider support. Inferred URLs are not tested
against live infrastructure. Existing configured monitor samples may provide
availability evidence without granting new network access.

Implementation and validation are tracked in [issue #155](https://github.com/roguespyder/homelab-ops/issues/155).
