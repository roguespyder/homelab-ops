# Optional Kubernetes inventory

Keep both files outside the checkout, owned by the operator and mode 0600.
Set OPS_KUBERNETES_FILE to an absolute path to a JSON array. Omit it to disable.
Each entry authorizes one connection. Use unique stable public IDs and display
names. Never put credentials in either. For example, replace the placeholders
in this template before use.

```json
[
  {"id":"lab","name":"Lab","mode":"kubeconfig","file":"/absolute/private/config","context":"chosen-context","connect":3,"read":8}
]
```

Inside a pod only, an alternative entry is
`{"id":"local","name":"Local","mode":"in-cluster"}`.
This explicitly uses the injected service host and port and mounted service
account CA and token. No authentication fallback. Up to 32 entries.
Invalid manifests fail startup. Credential errors affect only their instance.

Only select trusted files and inspect the selected HTTPS origin and CA before
authorizing it. Use a dedicated restricted credential. Kubeconfig requires
an exact context and inline token or inline client certificate and key data.
Use inline certificate-authority-data or system trust. No path prefixes,
external references, plugins, redirects, proxies or TLS bypasses. A restricted
urllib3 transport avoids Kubernetes loader side effects and payload logging.
Use short-lived credentials and rotate files externally.

Grant only GET /version for health. Inventory additionally needs GET /api/v1,
get on core namespaces restricted by resourceNames to kube-system, and
list on core nodes. Use a dedicated read-only ClusterRole with these rules.
No other resources or administrative grants are needed.

Connect and read inactivity timeouts are seconds (1–5 and 1–15).
Four shared worker slots reject excess operations. Cancellation or the
30-second caller deadline cannot interrupt blocking DNS, TLS or socket I/O.
Workers retain their slots until completion and may delay process exit.
Each response is limited to 4 MiB.
