# Portable Kubernetes discovery access

Use Bash at the repository root with the [development environment](development.md),
a trusted recent kubectl with Kustomize and `create token`, and a cluster with
RBAC and TokenRequest. The operator needs authorization to create and bind
these specific resources. The issuer only needs create on serviceaccounts/token
for this account. Neither grant belongs to discovery.

Use an explicitly authorized, stable, private source kubeconfig with an HTTPS
origin, inline PEM CA data and either an inline token or inline client certificate
and key. Inspect the context, endpoint, CA and identity privately before use.
Plugins, external references, impersonation, proxy settings and TLS overrides
are unsupported. Keep the source unchanged throughout. Disable shell tracing
and credential logging. Stop on any error.

## Review and create

Choose a new dedicated namespace and unique installation prefix (lowercase DNS
labels, prefix at most 40 characters). Keep the private working directory and
creation receipt outside Git. Retain these variables or restore the exact
values before later steps.

```bash
umask 077
export KUBECTL_KUBERC=false
read -r -p 'Absolute source kubeconfig path: ' src
read -r -p 'Exact authorized context: ' ctx
read -r -p 'New namespace: ' ns
read -r -p 'Installation prefix: ' prefix
read -r -p 'New absolute private directory: ' work
sa="${prefix}-roguespyder-discovery"
k=(kubectl --kubeconfig="${src:?}" --context="${ctx:?}")
mkdir -m 700 "${work:?}" &&
  cp -R deployment/kubernetes/rbac "$work/rbac" &&
  printf 'namespace: "%s"\nnamePrefix: "%s-"\n' "${ns:?}" "${prefix:?}" >> "$work/rbac/kustomization.yaml" &&
  kubectl kustomize "$work/rbac" > "$work/access.yaml" &&
  cat "$work/access.yaml"
```

Check all four names, the binding subject and roleRef, disabled automount,
and the [exact discovery rules](kubernetes.md). Verify the names are unused.
Only after review, create once. Creation refuses existing objects. On partial
failure inspect the receipt and cluster before any cleanup. Never adopt
existing objects or delete the entire render.

```bash
"${k[@]}" create -f "$work/access.yaml" \
  -o go-template='{{.kind}} {{.metadata.name}} {{.metadata.uid}}{{"\n"}}' > "$work/created" &&
  cat "$work/created"
```

## External host

On the backend host use the same selection variables and a private, owned
0700 directory (`work`) outside any Git checkout. If separate, select the
issuer's authorized source and context for that cluster locally. Keep
provisioning credentials off the application account where possible.
Use canonical absolute paths. Choose a new output directory for each instance.

```bash
read -r -p 'Stable lowercase instance ID: ' id
read -r -p 'Public display name: ' display
out="${work:?}/discovery"
issue=(backend/.venv/bin/python backend/kube_bootstrap.py
  --source "${src:?}" --context "${ctx:?}" --namespace "${ns:?}" --account "${sa:?}"
  --id "${id:?}" --name "${display:?}" --duration 1h --output "$out")
"${issue[@]}"
```

The script requests a temporary token for exactly the selected account.
It never applies RBAC or creates a token Secret. Only the API server determines
the actual expiration printed on success. Request positive whole seconds,
minutes or hours with s, m or h. Before expiry repeat with the same arguments
and the issuer's credential. Serialize renewal operations.

```bash
"${issue[@]}" --renew
```

Renewal replaces only the 0600 kubeconfig atomically. The next operation
reads it again. A changed CA, endpoint, identity or manifest requires review
and a fresh bundle. Expiry can make that provider unavailable.

## Verify and launch

Use the generated identity. Expect yes through the list loop followed by only no
answers. Investigate errors or unexpected grants before launch. Permissions
are additive, including group grants and default API discovery access.
Token issuance alone proves no permission boundary.

```bash
check=(kubectl --kubeconfig="${out:?}/kubeconfig" --context="${ns:?}/${sa:?}" auth can-i)
"${check[@]}" get /version
"${check[@]}" get /api/v1
"${check[@]}" get namespaces/kube-system
"${check[@]}" list nodes
for r in namespaces pods services persistentvolumes persistentvolumeclaims storageclasses.storage.k8s.io ingresses.networking.k8s.io endpointslices.discovery.k8s.io deployments.apps statefulsets.apps daemonsets.apps replicasets.apps jobs.batch cronjobs.batch; do
  "${check[@]}" list "$r" --all-namespaces
done
"${check[@]}" get namespaces/default
"${check[@]}" get nodes
"${check[@]}" list secrets -n "$ns"
"${check[@]}" create pods --subresource=exec -n "$ns"
"${check[@]}" patch nodes
"${check[@]}" create serviceaccounts --subresource=token -n "$ns"
```

With the existing shared application token configured, run in two terminals.

```bash
OPS_KUBERNETES_FILE="${out:?}/clusters.json" ./run_backend.sh passive
```

```bash
./run_frontend.sh
```

Follow [operator acceptance](kubernetes.md). For multiple installations repeat
with independent names, contexts, directories and IDs. Combine the generated
JSON array entries in a separate private 0600 manifest and point the backend
at that file. Leave each original intact for renewal. Future pods can select
this ServiceAccount and explicitly project a rotating token and CA at the
standard service account paths for in-cluster mode. Automount stays off.

## Remove

Stop both processes. Remove the instance from any combined manifest and
unset OPS_KUBERNETES_FILE including in .env if disabling. Restore the original
provisioning variables, verify the cluster and receipt and pause concurrent
changes. Check ownership and ensure no other consumers depend on the role.
Remove the binding first, then the account and role. The following function
requires an exact creation receipt match for each object.

```bash
remove_owned() {
  local kind=$1 name=$2 uid
  shift 2
  uid=$("${k[@]}" get "$kind" "$name" "$@" -o jsonpath='{.metadata.uid}') &&
    test -n "$uid" &&
    grep -Fxq "$kind $name $uid" "${work:?}/created" &&
    "${k[@]}" delete "$kind" "$name" "$@"
}
remove_owned ClusterRoleBinding "${sa:?}" &&
  remove_owned ServiceAccount "$sa" -n "${ns:?}" &&
  remove_owned ClusterRole "$sa"
```

Leave the namespace in place unless exclusively owned and verified empty of
unrelated resources, including custom resources. Namespace deletion cascades.
Only after that independent review run `remove_owned Namespace "${ns:?}"`.
On the external host remove only the generated files.

```bash
rm -- "${out:?}/kubeconfig" "$out/clusters.json" && rmdir -- "$out"
```

Renewing or deleting files does not revoke copied tokens. Removing the
binding withdraws its grants. Deleting the account invalidates its tokens
for Kubernetes API authentication after propagation. Allow for caches,
other grants and independent offline verifiers until actual expiry.

## Upgrade discovery rules in place

Restore the original provisioning variables and k array above, including the
exact context, prefix and receipt directory. Verify the cluster, binding,
subject and exclusive role ownership. Stop on drift or concurrent changes.
Review current rules and the proposed replacement. Use the repository root
and existing backend environment. Never rerun create or bootstrap for this change.

```bash
role=$("${k[@]}" get clusterrole "${sa:?}" -o json) &&
uid=$(jq -er '.metadata.uid' <<<"$role") &&
grep -Fxq "ClusterRole $sa $uid" "${work:?}/created" &&
rules=$(backend/.venv/bin/python -c 'import json,yaml
with open("deployment/kubernetes/rbac/access.yaml") as f:
    print(json.dumps(next(d["rules"] for d in yaml.safe_load_all(f) if d["kind"]=="ClusterRole")))') &&
patch=$(jq -ce --argjson rules "$rules" '
  select(.aggregationRule == null) |
  [{op:"test",path:"/metadata/uid",value:.metadata.uid},
   {op:"test",path:"/metadata/resourceVersion",value:.metadata.resourceVersion},
   {op:"replace",path:"/rules",value:$rules}]' <<<"$role") &&
jq '.rules' <<<"$role" && jq . <<<"$patch"
```

After successful review in the same shell, apply only this guarded change.
Repeat the permission checks above. Keep the original receipt and credentials.

```bash
"${k[@]}" patch clusterrole "${sa:?}" --type=json -p "${patch:?}"
```
