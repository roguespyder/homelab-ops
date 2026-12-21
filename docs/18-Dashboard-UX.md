# Phase 18 — Dashboard and UX

The launchpad provides manual bookmarks, passive Kubernetes service cards,
persistent presentation overrides, search, categories, favorites, pins and
ordering. The authenticated browser proxy restricts dashboard writes and the
backend stores data separately from the reconciled inventory.

See the [operator guide](operator-guide.md#dashboard-service-launchpad) and
[frontend architecture](architecture/frontend.md#dashboard-launchpad).
Gateway API discovery requires provider support. Inferred URLs are not tested
against live infrastructure. Existing configured monitor samples may provide
availability evidence without granting new network access.

Implementation and validation are tracked in [issue #155](https://github.com/roguespyder/homelab-ops/issues/155).
