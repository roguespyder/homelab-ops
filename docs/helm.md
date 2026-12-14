# Private Helm and Fleet evaluation

## Checkpoint

#121 merged as `22f04da43f3666743f1391b969a06d5529cbc415`. All three
push checks passed. Private [run 49116447519](https://github.com/roguespyder/homelab-ops/actions/runs/49116447519)
published v0.1.0-alpha.1 for linux/amd64. Both registry digests in
[values.yaml](../deploy/helm/ops/values.yaml) matched the release manifest.
All eight artifact checksums passed. See [release policy](releases.md)
and open risks #112 and #118. #122 on phase13-helm covers static and
CI acceptance. Live deployment and reconciliation remain outstanding.

## Prepare

Use [Compose](containers.md) for local evaluation. The following
commands are for a separately authorized operator, on a trusted private
cluster with amd64 workers and Kubernetes 1.30 or newer. Use Helm 3,
an explicitly selected context and a dedicated namespace. Set variables
in one shell. Do not put secret values in Git, Helm values or arguments.

```sh
export CTX='<approved-context>' NS='<dedicated-namespace>' RELEASE='<short-release-name>'
export PRIVATE='<absolute-private-directory>' VALUES='<private-values-file>'
export CHART=deploy/helm/ops
K=(kubectl --context "$CTX" --namespace "$NS")
H=(helm --kube-context "$CTX" --namespace "$NS")
kubectl --context "$CTX" create namespace "$NS"
```

Use a release name of at most 45 characters for the commands below.
Provision two distinct random 32–128 character secrets using the
[Compose instructions](containers.md) or a secret manager. Place
api_token and browser_password under PRIVATE and a **dedicated**
registry auth file with only pull permission on the two private
packages at PRIVATE/registry.json. Use an approved existing registry
credential with read:packages and repository access. Never copy an
administrator credential or an entire workstation credentials store.

```sh
"${K[@]}" create secret generic ops-access \
  --from-file=api_token="$PRIVATE/api_token" \
  --from-file=browser_password="$PRIVATE/browser_password"
"${K[@]}" create secret generic ops-registry --type=kubernetes.io/dockerconfigjson \
  --from-file=.dockerconfigjson="$PRIVATE/registry.json"
```

For a **new** values file only, run `cp deploy/fleet/evaluation.yaml "$VALUES"`.
Before continuing, review both image pins. For
[Phase 14](14-Infrastructure-Intelligence-and-Reconciliation.md#deployment-sequence), replace
both example digests with the verified release index digests. Preserve the
existing private values and storage settings on upgrade.

```sh
helm lint --strict "$CHART" -f "$VALUES"
helm template "$RELEASE" "$CHART" --namespace "$NS" -f "$VALUES"
"${H[@]}" upgrade --install "$RELEASE" "$CHART" -f "$VALUES" --wait --timeout 5m
"${K[@]}" get pods,services,pvc
"${K[@]}" port-forward --address 127.0.0.1 "service/ops-$RELEASE-frontend" 8080:8080
```

Skip creation of existing namespaces and externally managed Secrets.
Use http://127.0.0.1:8080 with operator and browser_password. Verify
both deployments ready, the PVC bound, and demo discovery isolated.
No backend host port is needed. The browser credential is single-user.
Keep both services internal. The backend independently checks bearer
authorization. Use a trusted network for pod traffic. Rotate credentials
in the external manager, then restart both deployments and verify readiness.
Changing a Secret's contents alone does not restart the processes.

```sh
for role in backend frontend; do
  "${K[@]}" rollout restart "deployment/ops-$RELEASE-$role"
  "${K[@]}" rollout status "deployment/ops-$RELEASE-$role"
done
```

## Optional integrations

Edit VALUES outside Git. Set demo false. For [Kubernetes discovery](kubernetes.md)
enable discovery.enabled with a stable discovery.instance and public
discovery.displayName. Choose discovery.createRBAC only with permission
for cluster-wide read access. Otherwise independently bind the backend
ServiceAccount to the [reviewed read-only permissions](kubernetes-access.md).
The projected short-lived token and CA are mounted only for discovery.
The backend mounts one read-only projection at `/run/secrets` (0440,
fsGroup 10001). The image aliases `/var/run` to `/run`. Keep the token and
CA below `kubernetes.io/serviceaccount/` in that projection so runtime
mount creation never writes into a read-only Secret. Avoid subPath so
kubelet updates remain visible. After a live rollout run
`bash scripts/validation/helm-live.sh NAMESPACE RELEASE` on the operator
host with the intended context. Offline CI cannot exercise OCI startup.
Verify discovery again after token rotation on the same pod.
The fixed kube-system resource name is required for the existing cluster
UID read. It does not select a deployment namespace. Do not grant Secrets
access or use a cluster administrator kubeconfig.

For telemetry put the [two-source private JSON](08-Telemetry-and-Observability.md) in
PRIVATE/integrations/sources.json. Use individually approved internal
HTTPS service URLs, a trusted CA and complete authorization headers at
/config paths. Only put the necessary files in this directory. Set
telemetry true and configurationSecret to ops-integrations. Enforce
upstream read-only GET permissions separately. Allow Prometheus buildinfo,
targets, query and query_range, and Alertmanager GET /api/v2/alerts.
Deny alert submissions, silence operations, admin and remote writes.
For optional [application](09-Application-and-Service-Discovery.md) or [management](10-Network-Infrastructure-Evidence.md)
configuration use endpoints.json or management.json in the same directory
and enable only the corresponding flag. Browser reads never authorize
management requests.

```sh
"${K[@]}" create secret generic ops-integrations --from-file="$PRIVATE/integrations"
"${H[@]}" upgrade "$RELEASE" "$CHART" -f "$VALUES" --wait --timeout 5m
```

Scheduling defaults off. Only enabled providers with an explicit policy
interval run periodically. The switch alone creates no schedule.
Pod replacement clears telemetry caches, in-flight work and manual sample
history. Recheck [live acceptance](08-Telemetry-and-Observability.md) after replacement.

For private ingress set ingress.enabled, ingress.className, ingress.host
and ingress.tlsSecret. Use an existing certificate for the exact host,
enforce TLS and preserve Host and Authorization at the trusted controller.
Require upstream access controls, audit and rate limits. This package
does not support public multi-user access. NetworkPolicies require an
enforcing CNI. When enabled, allow only the intended ingress peers in
networkPolicy.frontendFrom. DNS uses TCP and UDP 53 only to pods matching
networkPolicy.dnsPodLabels (default `k8s-app: kube-dns`) in
networkPolicy.dnsNamespace (default `kube-system`). Override both for
other resolvers. Use external policies for node-local DNS if needed.
When the chart's policies are enabled, backend egress defaults denied. Supply
networkPolicy.backendEgress rules scoped to approved DNS, API and
monitoring destinations. Validate connectivity and enforcement independently.

## Storage, upgrade and recovery

Use a dedicated filesystem volume with POSIX locking and UID 10001
write access. Set storage.storageClass or use the cluster default.
Prefer ReadWriteOncePod where supported. One replica and Recreate
prevent rollout overlap. ReadWriteOnce alone cannot fence multiple
writers on one node. Never run another release against this claim or
force-delete a writer on an unreachable node. A future PostgreSQL
migration needs transactional migration tests, backup compatibility,
scheduler coordination and shared cache consistency before scaling.

Before upgrading stop GitOps reconciliation if applicable. The following
example assumes CSI snapshots with an approved snapshot class. For
other storage use the storage operator's offline backup and restore
procedure. Keep an encrypted independent backup and test restoration.

```sh
export PVC="ops-$RELEASE-data" SNAP='<unique-backup-name>' SNAPCLASS='<approved-snapshot-class>'
"${K[@]}" scale "deployment/ops-$RELEASE-backend" --replicas=0
"${K[@]}" wait --for=delete pod -l "app.kubernetes.io/instance=$RELEASE,app.kubernetes.io/component=backend" --timeout=2m
"${K[@]}" create -f - <<YAML
apiVersion: snapshot.storage.k8s.io/v1
kind: VolumeSnapshot
metadata: {name: "$SNAP"}
spec:
  volumeSnapshotClassName: "$SNAPCLASS"
  source: {persistentVolumeClaimName: "$PVC"}
YAML
"${K[@]}" wait --for=jsonpath='{.status.readyToUse}'=true "volumesnapshot/$SNAP" --timeout=10m
"${H[@]}" history "$RELEASE"
"${H[@]}" upgrade "$RELEASE" "$CHART" -f "$VALUES" --wait --timeout 5m
```

For an existing claim set PVC to its name. Verify zero writer pods
before snapshot. Update approved image digests in VALUES before upgrade.
Confirm one ready backend after upgrade and restore its replica count to
one if manual scaling persisted. For a compatible rollback run
`"${H[@]}" rollback "$RELEASE" "<prior-revision>" --wait`. For a data
restore stop writers as above, use a fresh PVC and the matching prior
chart and image digests. Set storage.existingClaim to RESTORED in VALUES.

```sh
export RESTORED='<new-claim>' CLASS='<matching-storage-class>' SIZE='<at-least-original-capacity>'
"${K[@]}" create -f - <<YAML
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: "$RESTORED"}
spec:
  storageClassName: "$CLASS"
  accessModes: [ReadWriteOnce]
  resources: {requests: {storage: "$SIZE"}}
  dataSource: {apiGroup: snapshot.storage.k8s.io, kind: VolumeSnapshot, name: "$SNAP"}
YAML
"${H[@]}" upgrade "$RELEASE" "<prior-chart-path>" -f "$VALUES" --wait --timeout 5m
```

After backup and removal of any GitOps reconciliation use
`"${H[@]}" uninstall "$RELEASE" --wait`. Verify retained PVC and external
Secrets. Do not delete the namespace or claim as part of normal uninstall.

## Private homelab deployment

Use the root [rs_deploy_homelab.sh](../rs_deploy_homelab.sh) entry point with
the tracked [homelab values overlay](../deploy/helm/ops/values-homelab.yaml).
It requires an immutable private release artifact directory, verifies its
checksums and Grype reports, checks encrypted Secret status on every supplied
K3s control plane, confirms the existing PVC, validates DNS against the live
Traefik Service, and requires interactive confirmation of a tested encrypted
off-node backup before it creates cluster resources. It never changes the
K3s control plane or DNS.

The overlay routes HTTPS through the existing Traefik IngressClass and keeps
the frontend and backend Services internal. The deployment command derives
the frontend NetworkPolicy peer from the Traefik Service selector and adds
only TCP egress from the backend to the configured Ollama origin. Existing
policies remain in place. The Ollama model is preloaded; deployment does not
download models or enable OpenAI.

The current cert-manager CA Issuer is namespaced in `cattle-system`. The
deployment command asks it to issue a hostname certificate there, then copies
only that leaf TLS Secret into the application namespace for the Ingress.
The CA private key stays in its existing Secret. Supply a CA bundle already
trusted by the browser clients; the command verifies the issued chain and
hostname against it and requires an interactive confirmation that the CA has
been installed in every intended browser trust store. Do not trust an arbitrary
self-signed bundle just to make the check pass. The existing Traefik
LoadBalancer address is the HTTPS endpoint. The K3s API HA VIP is a separate
address for the control plane and is not the application endpoint. Preserving
a separate frontend LoadBalancer address would require adding another TLS
terminator or changing Traefik's Service.

For the existing Rancher Issuer, export only the public CA certificate to an
external path, then distribute it through the approved browser trust-store
management process before deployment:

```sh
kubectl --context "$RS_KUBE_CONTEXT" -n cattle-system get secret tls-rancher \
  -o jsonpath='{.data.tls\.crt}' | base64 -d > "$RS_CLIENT_CA_BUNDLE"
```

Never export or distribute the Secret's `tls.key`.

The command also refuses the current private-evaluation image authorization
after its 2027-01-13 review deadline; update #118 through review before any
later use of images with unresolved no-fix advisories.

Set `RS_KUBE_CONTEXT`, `RS_NAMESPACE`, `RS_RELEASE`,
`RS_CONTROL_PLANE_NODES`, `RS_TRAEFIK_NAMESPACE`, `RS_HOST`, `RS_OLLAMA_URL`,
`RS_CLIENT_CA_BUNDLE`, `RS_CERT_NAMESPACE`, `RS_CERT_ISSUER`,
`RS_CERTIFICATE_NAME`, `RS_ISSUED_SECRET`, `RS_TLS_SECRET_NAME`, and
`RS_ARTIFACT_DIR`, and `RS_RELEASE_RUN_ID` in the operator shell. The control
plane SSH list must match all three control-plane node names returned by the
selected Kubernetes context. Keep CA bundles and release artifacts outside
Git. The command verifies that the manifest came from the successful private
release workflow for its source commit. It performs no Helm upgrade if Secret
encryption is disabled, a server status is inconsistent, the release contains
a blocking scanner finding, DNS does not point to Traefik, the certificate is
not trusted by the supplied client trust bundle, or backup confirmation is
missing.

## Fleet

In a separate approved environment configuration repository stage
[the example files](../deploy/fleet/) beside a reviewed copy of the
versioned chart in a subdirectory named chart. Replace defaultNamespace
with the target namespace. Use a distinct values file per environment
and update valuesFiles accordingly. Keep only Secret references and
approved digests in Git. Provision Secrets first. Configure the existing
Fleet controller to target only this bundle and the intended cluster.
Do not manage a release concurrently with direct Helm commands.
Verify Ready, no drift, a single backend pod, bound storage and usable
private access. Roll back by reverting the environment commit after
confirming storage compatibility. Pause reconciliation before restoring
data. No Fleet registration or cluster deployment was tested.

## Offline acceptance

Run `backend/.venv/bin/python scripts/ci/chart.py` from the repository
root on Linux amd64 with the project environment. This downloads
checksum-verified tools and pinned schemas, renders synthetic profiles
with no kubeconfig, and checks security invariants. The synthetic inference
profiles verify backend-only configuration and Secret references. Static checks
cannot verify a storage driver, CNI, controller, registry pull or live
backup and restore.

## Assistant

Use images built from a tree that includes the desired Assistant features. Pin reviewed digests.
The chart's existing release digests predate this feature. Defaults run
deterministic assessment. For optional inference set `demo=false` and
`intelligence.enabled=true`, select `intelligence.provider` and
`intelligence.model`, then configure the selected provider.

- Ollama requires `intelligence.ollamaBaseUrl` and a preloaded model with
  schema support. Supply the approved origin in private values. The chart
  renders it in a ConfigMap. Keep credentials, paths and queries out of it.
- OpenAI requires `intelligence.openaiSecret`, the name of an existing
  Secret containing `openai_api_key`. Only the backend receives this
  optional key through `OPS_OPENAI_API_KEY`. The reference name is required at
  render time. A missing Secret or key leaves inference unavailable at runtime.
  Restart the backend after provisioning or rotating the key.
- Set `intelligence.ollamaAllowedOrigins` to authorize additional origins
  for runtime selection. Set `intelligence.allowOpenAI=true` with the
  existing Secret reference to authorize runtime selection of OpenAI when
  another provider is the deployment default. Both require the deployment
  inference flag to make provider calls. Existing egress rules still apply.
- Runtime settings live in the application database. Reset restores
  the chart-managed startup settings.

Review [limits and data sharing](configuration.md#assistant) first.
Permit only required backend DNS and provider egress if enabling inference.
With chart policies enabled, review `networkPolicy.backendEgress`. The
frontend DNS rule doesn't cover the backend. Inference adds no egress
grants or RBAC. Keep the dashboard private.
