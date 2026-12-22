#!/usr/bin/env bash
# Guarded private evaluation deployment. Run from an operator host with
# kubectl, Helm, SSH access to every K3s server, and a trusted client CA bundle.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "required command missing: $1"; }

case "${1:-}" in
    --help) echo "Usage: ./rs_deploy_homelab.sh [--help|--status]"; exit 0;;
    --status) echo "Local release evidence: ${RS_ARTIFACT_DIR:-unset}"; echo "Backup receipt: ${RS_BACKUP_RECEIPT:-unset}"; exit 0;;
    "") ;;
    *) die "unknown deployment option";;
esac

for command in kubectl helm ssh jq python3 openssl curl sha256sum getent gh; do need "$command"; done

: "${RS_KUBE_CONTEXT:?set RS_KUBE_CONTEXT to the approved kubeconfig context}"
: "${RS_NAMESPACE:?set RS_NAMESPACE to roguespyder-eval}"
: "${RS_RELEASE:?set RS_RELEASE to inventory}"
: "${RS_CONTROL_PLANE_NODES:?set RS_CONTROL_PLANE_NODES to all K3s control-plane SSH targets}"
: "${RS_TRAEFIK_NAMESPACE:?set RS_TRAEFIK_NAMESPACE to traefik}"
: "${RS_HOST:?set RS_HOST to the approved application DNS name}"
: "${RS_OLLAMA_URL:?set RS_OLLAMA_URL to the approved Ollama origin}"
: "${RS_CLIENT_CA_BUNDLE:?set RS_CLIENT_CA_BUNDLE to the client-trusted CA bundle file}"
: "${RS_CERT_NAMESPACE:?set RS_CERT_NAMESPACE to the namespace containing the approved cert-manager Issuer}"
: "${RS_CERT_ISSUER:?set RS_CERT_ISSUER to the approved cert-manager Issuer name}"
: "${RS_CERTIFICATE_NAME:?set RS_CERTIFICATE_NAME to a dedicated Certificate object name}"
: "${RS_ISSUED_SECRET:?set RS_ISSUED_SECRET to the cert-manager output Secret name}"
: "${RS_TLS_SECRET_NAME:?set RS_TLS_SECRET_NAME to the application namespace TLS Secret name}"
: "${RS_ARTIFACT_DIR:?set RS_ARTIFACT_DIR to the verified private release artifact directory}"
: "${RS_RELEASE_RUN_ID:?set RS_RELEASE_RUN_ID to the successful private-release workflow run ID}"
: "${RS_BACKUP_RECEIPT:?set RS_BACKUP_RECEIPT to a fresh verified backup receipt}"

[[ "$RS_NAMESPACE" == roguespyder-eval && "$RS_RELEASE" == inventory ]] || die "unexpected evaluation release or namespace"
python3 - "$RS_HOST" <<'PY' || die "invalid DNS hostname"
import re
import sys

host = sys.argv[1]
labels = host.split(".")
if (
    host != host.lower()
    or len(host) > 253
    or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in labels
    )
):
    raise SystemExit(1)
PY
for label in "$RS_CERT_NAMESPACE" "$RS_CERT_ISSUER" "$RS_CERTIFICATE_NAME" "$RS_ISSUED_SECRET" "$RS_TLS_SECRET_NAME"; do
    [[ "$label" =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || die "invalid Kubernetes name"
done
[[ -r "$RS_CLIENT_CA_BUNDLE" ]] || die "client-trusted CA bundle is not readable"
[[ -d "$RS_ARTIFACT_DIR" ]] || die "private release artifact directory is missing"
python3 - "$RS_BACKUP_RECEIPT" <<'PY' || die "backup receipt is incomplete, stale, or SQLite-only"
import json,sys
from datetime import datetime,timezone
from pathlib import Path
r=json.loads(Path(sys.argv[1]).read_text())
stamp=datetime.strptime(r['timestamp_utc'], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
if r.get('schema')!=1 or r.get('status')!='complete' or r.get('scope')!='sqlite-and-pvc' or not 0 <= (datetime.now(timezone.utc)-stamp).total_seconds() <= 86400:
    raise SystemExit(1)
PY

CHART="$ROOT/deploy/helm/ops"
OVERLAY="$CHART/values-homelab.yaml"
MANIFEST="$RS_ARTIFACT_DIR/manifest.json"
[[ -f "$MANIFEST" && -f "$RS_ARTIFACT_DIR/SHA256SUMS" ]] || die "release manifest/checksums are missing"
(cd "$RS_ARTIFACT_DIR" && sha256sum -c SHA256SUMS)

# Verify the immutable candidate and its unfiltered scanner reports before
# making any cluster changes. Every critical and every fixable high blocks.
python3 - "$MANIFEST" "$RS_ARTIFACT_DIR" "$ROOT" <<'PY'
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

manifest_path, artifact_dir, root = map(Path, sys.argv[1:])
manifest = json.loads(manifest_path.read_text())
version = manifest.get("version", "")
revision = manifest.get("revision", "")
if version == "v0.1.0-alpha.1" or not re.fullmatch(r"v0\.1\.0-(?:alpha|beta|rc)\.\d+", version):
    raise SystemExit("candidate must be a new private prerelease, not alpha.1")
head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
if revision != head:
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise SystemExit("invalid release source revision")
    subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", revision, head], check=True)
    changed = subprocess.check_output(["git", "-C", str(root), "diff", "--name-only", revision, head], text=True).splitlines()
    if any(path != "scripts/deploy/homelab.sh" for path in changed):
        raise SystemExit("release source differs beyond the deployment-only script")
    print("Verified release ancestor with deployment-only script changes")
if datetime.now(timezone.utc).date().isoformat() > "2027-01-13":
    raise SystemExit("the documented private-evaluation image risk review has expired")
chart_text = (root / "deploy/helm/ops/Chart.yaml").read_text()
chart_version = re.search(r"(?m)^appVersion:\s*[\"']?([^\"'\s]+)", chart_text)
if not chart_version or chart_version.group(1) != version:
    raise SystemExit("chart appVersion must match the private image release")
for service in ("backend", "frontend", "dependencies"):
    if service != "dependencies":
        image = manifest.get("images", {}).get(service, {})
        expected_repository = f"ghcr.io/roguespyder/homelab-ops-{service}"
        if image.get("repository") != expected_repository:
            raise SystemExit(f"{service} repository does not match the private package")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image.get("digest", "")):
            raise SystemExit(f"{service} release digest is missing or mutable")
    report_path = artifact_dir / f"{service}.grype.json"
    if not report_path.is_file():
        raise SystemExit(f"{service} Grype report is missing")
    report = json.loads(report_path.read_text())
    matches = report.get("matches")
    if not isinstance(matches, list):
        raise SystemExit(f"{service} report is empty or malformed")
    sbom_path = artifact_dir / f"{service}.spdx.json"
    if not sbom_path.is_file() or not json.loads(sbom_path.read_text()).get("packages"):
        raise SystemExit(f"{service} SBOM is missing or empty")
    blocking = [
        m for m in matches
        if m.get("vulnerability", {}).get("severity") == "Critical"
        or (
            m.get("vulnerability", {}).get("severity") == "High"
            and m.get("vulnerability", {}).get("fix", {}).get("state")
            not in {"wont-fix", "not-fixed"}
        )
    ]
    if blocking:
        raise SystemExit(f"{service} report contains critical or fixable high findings")
    if service == "dependencies":
        print("locked dependencies: scanner report has no critical or unresolved high findings")
    else:
        print(f"{service}: {image['digest']}; scanner report has no critical or unresolved high findings")
print(f"release source {revision}; version {version}")
PY

gh issue view 166 --repo roguespyder/homelab-ops --json state,comments | python3 -c '
import json,sys
from pathlib import Path

issue=json.load(sys.stdin)
manifest=json.loads(Path(sys.argv[1]).read_text())
required=["Security reassessment approved", manifest["version"], manifest["revision"]]
required.extend(image["digest"] for image in manifest["images"].values())
if issue["state"]!="OPEN" or not any(
    comment.get("authorAssociation") in {"OWNER","MEMBER"}
    and all(value in comment["body"] for value in required)
    for comment in issue["comments"]
):
    raise SystemExit("Issue #166 requires authorized current-release security reassessment with exact revision and image digests")
' "$MANIFEST"

gh run view "$RS_RELEASE_RUN_ID" --repo roguespyder/homelab-ops --json workflowName,conclusion,headSha,headBranch,event | python3 -c '
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text())
if str(manifest.get("run_id")) != sys.argv[2]:
    raise SystemExit("Release run ID does not match manifest")
run = json.load(sys.stdin)
if (
    run.get("workflowName") != "Private distribution"
    or run.get("conclusion") != "success"
    or run.get("headBranch") != "main"
    or run.get("event") != "workflow_dispatch"
    or run.get("headSha") != manifest.get("revision")
):
    raise SystemExit("artifact is not bound to a successful private release on main")
print("verified private release workflow run " + run["headSha"])
' "$MANIFEST" "$RS_RELEASE_RUN_ID"

OLLAMA_INFO=$(python3 - "$RS_OLLAMA_URL" <<'PY'
import ipaddress
import json
import sys
from urllib.parse import urlsplit

url = urlsplit(sys.argv[1])
if url.scheme != "http" or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
    raise SystemExit("Ollama URL must be a plain HTTP origin without credentials or path")
address = ipaddress.ip_address(url.hostname)
if address.version != 4:
    raise SystemExit("Ollama egress currently requires an IPv4 destination")
port = url.port or 11434
if not 1 <= port <= 65535:
    raise SystemExit("invalid Ollama port")
print(json.dumps({"cidr": f"{address}/32", "port": port, "origin": f"http://{address}" + (f":{port}" if port != 80 else "")}, separators=(",", ":")))
PY
)
OLLAMA_ORIGIN=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["origin"])' "$OLLAMA_INFO")
OLLAMA_EGRESS=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(json.dumps([{"to":[{"ipBlock":{"cidr":d["cidr"]}}],"ports":[{"port":d["port"],"protocol":"TCP"}]}],separators=(",",":")))' "$OLLAMA_INFO")

# Permit the translated Kubernetes Ollama endpoint as well as its LB origin.
OLLAMA_EGRESS=$(python3 -c '
import json
import sys

rules = json.loads(sys.argv[1])
rules.append({
    "to": [{
        "namespaceSelector": {
            "matchLabels": {
                "kubernetes.io/metadata.name": "ollama"
            }
        },
        "podSelector": {
            "matchLabels": {
                "app": "ollama",
                "app.kubernetes.io/instance": "ollama",
                "app.kubernetes.io/name": "ollama"
            }
        }
    }],
    "ports": [{
        "port": 11434,
        "protocol": "TCP"
    }]
})
print(json.dumps(rules, separators=(",", ":")))
' "$OLLAMA_EGRESS")


K=(kubectl --context "$RS_KUBE_CONTEXT")
H=(helm --kube-context "$RS_KUBE_CONTEXT" --namespace "$RS_NAMESPACE")

# Kubernetes API service and translated endpoints, plus cluster DNS.
api_service=$("${K[@]}" -n default get service kubernetes -o json)
api_endpoints=$("${K[@]}" -n default get endpoints kubernetes -o json)
OLLAMA_EGRESS=$(python3 - "$OLLAMA_EGRESS" "$api_service" "$api_endpoints" <<'PYEGRESS'
import ipaddress,json,sys
rules,service,endpoints=map(json.loads,sys.argv[1:])
def rule(address,port):
    ip=ipaddress.ip_address(address)
    return {"to":[{"ipBlock":{"cidr":f"{ip}/{ip.max_prefixlen}"}}],
            "ports":[{"port":port,"protocol":"TCP"}]}
for port in service["spec"]["ports"]:
    rules.append(rule(service["spec"]["clusterIP"],port["port"]))
for subset in endpoints.get("subsets",[]):
    for address in subset.get("addresses",[]):
        for port in subset["ports"]:
            rules.append(rule(address["ip"],port["port"]))
rules.append({"to":[{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":"kube-system"}},
                     "podSelector":{"matchLabels":{"k8s-app":"kube-dns"}}}],
              "ports":[{"port":53,"protocol":"UDP"},{"port":53,"protocol":"TCP"}]})
print(json.dumps(rules))
PYEGRESS
)

database_snapshot() {
    local pod=$1
    "${K[@]}" -n "$RS_NAMESPACE" exec -i "$pod" -- python - <<'PY'
import json
import sqlite3
from pathlib import Path

snapshot = {}
for path in sorted(Path("/data").glob("*.sqlite")):
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    result = connection.execute("PRAGMA integrity_check").fetchone()
    if result != ("ok",):
        raise SystemExit(f"SQLite integrity check failed for {path.name}")
    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    counts = {}
    for (table,) in tables:
        identifier = '"' + table.replace('"', '""') + '"'
        counts[table] = connection.execute(
            f"SELECT count(*) FROM {identifier}"
        ).fetchone()[0]
    snapshot[path.name] = counts
    connection.close()
if not snapshot:
    raise SystemExit("no persistent SQLite database found")
print(json.dumps(snapshot, sort_keys=True))
PY
}

# K3s status output is filtered before display; key names and values stay hidden.
read -r -a control_planes <<<"${RS_CONTROL_PLANE_NODES//,/ }"
[[ "${#control_planes[@]}" == 3 ]] || die "provide all three K3s control-plane SSH targets"
cluster_planes=$("${K[@]}" get nodes -l node-role.kubernetes.io/control-plane -o json | python3 -c 'import json,sys; print(" ".join(sorted(n["metadata"]["name"] for n in json.load(sys.stdin)["items"])))')
requested_planes=$(printf '%s\n' "${control_planes[@]}" | sort | paste -sd' ' -)
[[ "$cluster_planes" == "$requested_planes" ]] || die "SSH target list must match all three Kubernetes control-plane node names"
# Temporary private-evaluation exception tracked in issue #126.
if [[ "${RS_ALLOW_UNENCRYPTED_SECRETS_EVAL:-}" == "ISSUE-126" ]]; then
    [[ "$RS_NAMESPACE" == roguespyder-eval ]] || die "exception restricted to evaluation namespace"
    printf '\nWARNING: K3s Secret encryption remains disabled.\n'
    printf 'Proceeding under approved private-evaluation exception #126.\n'
    printf 'This deployment is not certified production-ready.\n'
else
# Cache only successful verification, bound to cluster and control-plane identities.
baseline_dir="${RS_STATE_ROOT:-$HOME/.local/state/roguespyder}/security"
mkdir -p -m 700 "$baseline_dir"
chmod 700 "$baseline_dir"
baseline="$baseline_dir/k3s-encryption.json"
cluster_identity=$("${K[@]}" get namespace kube-system -o jsonpath='{.metadata.uid}')
plane_identity=$("${K[@]}" get nodes -l node-role.kubernetes.io/control-plane -o json | python3 -c 'import json,sys; print(json.dumps(sorted((n["metadata"]["name"],n["metadata"]["uid"],n["status"]["nodeInfo"]["kubeletVersion"]) for n in json.load(sys.stdin)["items"])))')
if [[ "${RS_REFRESH_ENCRYPTION_BASELINE:-0}" != 1 ]] && python3 - "$baseline" "$cluster_identity" "$plane_identity" <<'PYBASELINE'
import json, os, stat, sys, time
from pathlib import Path
p = Path(sys.argv[1])
try:
    st = p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600:
        raise ValueError("unsafe receipt")
    r = json.loads(p.read_text())
    assert r["cluster"] == sys.argv[2] and r["planes"] == json.loads(sys.argv[3])
    assert r["verified"] is True and 0 <= time.time() - r["timestamp"] <= 30 * 86400
except (OSError, ValueError, KeyError, TypeError, AssertionError):
    sys.exit(1)
PYBASELINE
then
    printf 'Using verified K3s encryption baseline (maximum age 30 days).\n'
else
rm -f -- "$baseline"
for node in "${control_planes[@]}"; do
    printf 'Checking K3s Secret encryption on %s (SSH/sudo may prompt; key details are filtered).\n' "$node"
    ssh -tt "$node" 'sudo k3s secrets-encrypt status' | tr -d '\r' | awk '
        /\[sudo\] password for/ { print; next }
        /Encryption Status:/ { print; enabled = ($0 ~ /Encryption Status: Enabled$/) }
        /Current Rotation Stage:/ { print; finished = ($0 ~ /Current Rotation Stage: reencrypt_finished$/) }
        /Server Encryption Hashes:/ { print; hashes = ($0 ~ /Server Encryption Hashes: All hashes match$/) }
        END { exit !(enabled && finished && hashes) }
    ' || die "K3s Secret encryption is disabled, inconsistent, or incomplete on $node"
    printf 'K3s Secret encryption verified on %s\n' "$node"
done
python3 - "$baseline" "$cluster_identity" "$plane_identity" <<'PYBASELINE'
import json, os, sys, tempfile, time
from pathlib import Path
p = Path(sys.argv[1])
with tempfile.NamedTemporaryFile(mode="w", dir=p.parent, delete=False) as f:
    json.dump({"cluster": sys.argv[2], "planes": json.loads(sys.argv[3]), "verified": True, "timestamp": time.time()}, f)
    os.fchmod(f.fileno(), 0o600)
os.replace(f.name, p)
PYBASELINE
fi
fi

[[ -f "$OVERLAY" ]] || die "homelab overlay is missing"
[[ -f "$RS_CLIENT_CA_BUNDLE" ]] || die "client CA bundle is missing"
"${K[@]}" get namespace "$RS_NAMESPACE" >/dev/null
"${K[@]}" get secret ops-access ops-registry -n "$RS_NAMESPACE" >/dev/null
backup_revision=$("${K[@]}" -n "$RS_NAMESPACE" get deployment "ops-$RS_RELEASE-backend" -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
python3 - "$RS_BACKUP_RECEIPT" "$backup_revision" <<'PYBACKUP'
import json,sys
from pathlib import Path
receipt=json.loads(Path(sys.argv[1]).read_text())
if receipt["source_deployment_revision"]!=sys.argv[2] or receipt["pvc"]!="ops-inventory-data":
    raise SystemExit("Backup is for another deployment revision or PVC")
PYBACKUP
release_status=$("${H[@]}" status "$RS_RELEASE" -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("info",{}).get("status",d.get("status","")))')
[[ "$release_status" == deployed ]] || die "the existing Helm release is not deployed"
"${K[@]}" get pvc ops-inventory-data -n "$RS_NAMESPACE" -o json | python3 -c 'import json,re,sys; p=json.load(sys.stdin); q=p["spec"]["resources"]["requests"]["storage"]; m=re.fullmatch(r"([0-9]+)(Ki|Mi|Gi|Ti)",q); scale={"Ki":2**10,"Mi":2**20,"Gi":2**30,"Ti":2**40}; assert p["status"]["phase"] == "Bound" and m and int(m.group(1))*scale[m.group(2)] >= 5*2**30'
[[ "$("${K[@]}" get deployment "ops-$RS_RELEASE-backend" -n "$RS_NAMESPACE" -o jsonpath='{.spec.replicas}')" == 1 ]] || die "expected one backend replica"
"${K[@]}" -n "$RS_NAMESPACE" get deployment "ops-$RS_RELEASE-backend" -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); p=d["spec"]["template"]["spec"]; claims=[v.get("persistentVolumeClaim",{}).get("claimName") for v in p["volumes"]]; assert "ops-inventory-data" in claims and {s["name"] for s in p.get("imagePullSecrets",[])} >= {"ops-registry"}'
TRAEFIK_IP=$("${K[@]}" -n "$RS_TRAEFIK_NAMESPACE" get service traefik -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
[[ -n "$TRAEFIK_IP" ]] || die "Traefik LoadBalancer address is unavailable"
DNS_IPS=$(getent ahostsv4 "$RS_HOST" | awk '{print $1}' | sort -u)
[[ "$DNS_IPS" == "$TRAEFIK_IP" ]] || die "$RS_HOST must resolve only to Traefik at $TRAEFIK_IP before deployment"

issuer_ready=$("${K[@]}" -n "$RS_CERT_NAMESPACE" get issuer "$RS_CERT_ISSUER" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}')
[[ "$issuer_ready" == True ]] || die "approved cert-manager Issuer is not Ready"
"${K[@]}" -n "$RS_TRAEFIK_NAMESPACE" get service traefik -o json | python3 -c 'import json,sys; s=json.load(sys.stdin); assert s["spec"].get("selector"), "Traefik Service selector is missing"'
"${K[@]}" -n "$RS_TRAEFIK_NAMESPACE" get deployment traefik -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); args=" ".join(a for c in d["spec"]["template"]["spec"]["containers"] for a in c.get("args",[])); assert "--entryPoints.websecure.address=" in args, "Traefik websecure entrypoint is unavailable"'

printf '\nBefore continuing, verify a fresh encrypted off-node backup of the current PVC and tested restore evidence.\n'
[[ -t 0 ]] || die "interactive backup confirmation is required"
read -r -p 'Type BACKUP-VERIFIED to confirm: ' backup_ack
[[ "$backup_ack" == BACKUP-VERIFIED ]] || die "backup confirmation was not provided"
printf '\nConfirm the Rancher CA has been installed in every intended browser client trust store.\n'
read -r -p 'Type BROWSER-CA-TRUSTED to confirm: ' trust_ack
[[ "$trust_ack" == BROWSER-CA-TRUSTED ]] || die "browser CA trust confirmation was not provided"
backend_before=$("${K[@]}" -n "$RS_NAMESPACE" get pod -l "app.kubernetes.io/instance=$RS_RELEASE,app.kubernetes.io/component=backend" -o jsonpath='{.items[0].metadata.name}')
db_before=$(database_snapshot "$backend_before")

# Create a dedicated leaf certificate using the approved namespaced Issuer.
# Only the leaf TLS Secret is copied to the application namespace; the CA key
# remains in its existing namespace and is never read by this script.
"${K[@]}" apply -f - <<YAML
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: ${RS_CERTIFICATE_NAME}
  namespace: ${RS_CERT_NAMESPACE}
spec:
  secretName: ${RS_ISSUED_SECRET}
  duration: 2160h
  renewBefore: 360h
  dnsNames:
    - ${RS_HOST}
  issuerRef:
    group: cert-manager.io
    kind: Issuer
    name: ${RS_CERT_ISSUER}
YAML
"${K[@]}" -n "$RS_CERT_NAMESPACE" wait --for=condition=Ready "certificate/$RS_CERTIFICATE_NAME" --timeout=120s
"${K[@]}" -n "$RS_CERT_NAMESPACE" get secret "$RS_ISSUED_SECRET" -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl verify -CAfile "$RS_CLIENT_CA_BUNDLE" -verify_hostname "$RS_HOST" /dev/stdin
"${K[@]}" -n "$RS_CERT_NAMESPACE" get secret "$RS_ISSUED_SECRET" -o json | jq -e --arg ns "$RS_NAMESPACE" --arg name "$RS_TLS_SECRET_NAME" '
  select(.type == "kubernetes.io/tls" and .data["tls.crt"] != null and .data["tls.key"] != null)
  | {apiVersion:"v1",kind:"Secret",metadata:{name:$name,namespace:$ns},type:"kubernetes.io/tls",data:{"tls.crt":.data["tls.crt"],"tls.key":.data["tls.key"]}}' | "${K[@]}" apply -f - >/dev/null

FRONTEND_FROM=$("${K[@]}" -n "$RS_TRAEFIK_NAMESPACE" get service traefik -o json | python3 -c 'import json,sys; ns=sys.argv[1]; s=json.load(sys.stdin); labels=s.get("spec",{}).get("selector"); assert labels, "Traefik Service selector is missing"; print(json.dumps([{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":ns}},"podSelector":{"matchLabels":labels}}],separators=(",",":")))' "$RS_TRAEFIK_NAMESPACE")

VALUES_ARGS=(-f "$OVERLAY" --set-string "ingress.host=$RS_HOST" --set-string "ingress.tlsSecret=$RS_TLS_SECRET_NAME" --set-string "intelligence.ollamaBaseUrl=$OLLAMA_ORIGIN" --set-json "networkPolicy.frontendFrom=$FRONTEND_FROM" --set-json "networkPolicy.backendEgress=$OLLAMA_EGRESS")
if [[ -n ${RS_LAN_VALUES_FILE:-} ]]; then
    [[ -r "$RS_LAN_VALUES_FILE" ]] || die "LAN values file is unreadable"
    lan_values=$(python3 - "$RS_LAN_VALUES_FILE" <<'PYLAN'
import ipaddress,json,sys
from pathlib import Path
settings=json.loads(Path(sys.argv[1]).read_text())
if set(settings)!={"enabled","authorizedNetworks","excludedNetworks"}:
    raise SystemExit("LAN configuration must contain only discovery settings")
private=[ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")]
for cidr in settings["authorizedNetworks"]:
    network=ipaddress.ip_network(cidr)
    if not any(network.subnet_of(n) for n in private):
        raise SystemExit("LAN authorization must use private IPv4 CIDRs")
print(json.dumps(settings))
PYLAN
)
    VALUES_ARGS+=(--set-json "lanDiscovery=$lan_values")
fi
for service in backend frontend; do
    digest=$(python3 - "$MANIFEST" "$service" <<'PY'
import json
import sys
print(json.load(open(sys.argv[1]))["images"][sys.argv[2]]["digest"])
PY
)
    VALUES_ARGS+=(--set-string "$service.image.digest=$digest")
done

helm lint --strict "$CHART" "${VALUES_ARGS[@]}"
helm template "$RS_RELEASE" "$CHART" --namespace "$RS_NAMESPACE" "${VALUES_ARGS[@]}" >/dev/null
previous_revision=$("${H[@]}" history "$RS_RELEASE" -o json | python3 -c 'import json,sys; h=json.load(sys.stdin); rows=[r for r in h if r.get("status")=="deployed"]; assert rows, "no healthy deployed Helm revision"; print(rows[-1]["revision"])')
upgrade_complete=0
rollback_on_failure() {
    local result=$?
    trap - EXIT
    if (( result != 0 && upgrade_complete )); then
        printf 'Live acceptance failed; rolling back inventory to Helm revision %s.\n' "$previous_revision" >&2
        "${H[@]}" rollback "$RS_RELEASE" "$previous_revision" --wait --timeout 10m || printf 'Automatic rollback failed; inspect Helm history immediately.\n' >&2
    fi
    exit "$result"
}
trap rollback_on_failure EXIT
"${H[@]}" upgrade --install "$RS_RELEASE" "$CHART" "${VALUES_ARGS[@]}" --rollback-on-failure --wait --timeout 10m --history-max 10
upgrade_complete=1

for role in backend frontend; do
    "${K[@]}" -n "$RS_NAMESPACE" rollout status "deployment/ops-$RS_RELEASE-$role" --timeout=5m
done
bash "$ROOT/scripts/validation/helm-live.sh" "$RS_NAMESPACE" "$RS_RELEASE"

backend_pod=$("${K[@]}" -n "$RS_NAMESPACE" get pod -l "app.kubernetes.io/instance=$RS_RELEASE,app.kubernetes.io/component=backend" -o jsonpath='{.items[0].metadata.name}')
db_after=$(database_snapshot "$backend_pod")
python3 - "$db_before" "$db_after" <<'PY'
import json
import sys

before = json.loads(sys.argv[1])
after = json.loads(sys.argv[2])

if not before:
    raise SystemExit("No pre-upgrade database snapshot")

for database, tables in before.items():
    if database not in after:
        raise SystemExit(f"Missing database: {database}")

    for table, count in tables.items():
        if table not in after[database]:
            raise SystemExit(f"Missing existing table: {database}/{table}")

        actual = after[database][table]

        if actual != count:
            raise SystemExit(
                f"Existing table count changed: "
                f"{database}/{table}: {count} -> {actual}"
            )

        print(f"Preserved: {database}/{table}: {actual} rows")

    for table in sorted(set(after[database]) - set(tables)):
        print(f"Additive schema migration: {database}/{table}")

print("Persistent SQLite integrity and existing table counts preserved")
PY
"${K[@]}" -n "$RS_NAMESPACE" exec -i "$backend_pod" -- python - <<'PY' || printf 'WARNING: Optional AI provider probe failed; continuing application acceptance.\n' >&2
import json
from pathlib import Path
from urllib.request import Request, urlopen

token = Path("/run/secrets/api_token").read_text().strip()
request = Request(
    "http://127.0.0.1:8000/api/v1/intelligence/configuration/test",
    data=b"",
    headers={"Authorization": "Bearer " + token},
    method="POST",
)
with urlopen(request, timeout=8) as response:
    probe = json.load(response)
# The configuration test verifies the active model internally.
# Model enumeration belongs to the separate /configuration/models API.
if probe.get("status") != "reachable":
    print("WARNING: Optional AI provider unavailable: " + str(probe.get("status")))
else:
    print("PASS: AI provider and configured model verified")

PY

frontend_pod=$("${K[@]}" -n "$RS_NAMESPACE" get pod -l "app.kubernetes.io/instance=$RS_RELEASE,app.kubernetes.io/component=frontend" -o jsonpath='{.items[0].metadata.name}')
"${K[@]}" -n "$RS_NAMESPACE" exec -i "$frontend_pod" -- node - <<'JS'
const fs = require('node:fs')
const http = require('node:http')
const host = new URL(process.env.PUBLIC_ORIGIN).host
const password = fs.readFileSync('/run/secrets/browser_password', 'utf8').trim()
const authorization = 'Basic ' + Buffer.from('operator:' + password).toString('base64')
const request = http.request({
  hostname: '127.0.0.1',
  port: 8080,
  path: '/',
  headers: { host, authorization },
}, response => {
  response.resume()
  response.on('end', () => {
    if (response.statusCode !== 200) process.exit(1)
    process.stdout.write('Authenticated frontend check passed\\n')
  })
})
request.on('error', () => process.exit(1))
request.end()
JS

status=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' --cacert "$RS_CLIENT_CA_BUNDLE" --resolve "$RS_HOST:443:$TRAEFIK_IP" "https://$RS_HOST/")
[[ "$status" == 401 ]] || die "expected anonymous frontend request to return 401; got $status"
printf 'HTTPS via Traefik address returned anonymous 401; authenticated access remains required.\n'
"${K[@]}" -n "$RS_NAMESPACE" get pods -l "app.kubernetes.io/instance=$RS_RELEASE" -o json | python3 -c 'import json,sys; p=json.load(sys.stdin)["items"]; assert len(p)==2 and all(x["status"]["phase"]=="Running" and all(c["ready"] and c["restartCount"]==0 for c in x["status"].get("containerStatuses",[])) for x in p), "unexpected pod state or restart"'
python3 - "$RS_KUBE_CONTEXT" "$RS_NAMESPACE" "$RS_RELEASE" <<'PY'
import json
import subprocess
import sys

context, namespace, release = sys.argv[1:]
base = ["kubectl", "--context", context, "-n", namespace]
pods = json.loads(
    subprocess.check_output(
        base + ["get", "pods", "-l", f"app.kubernetes.io/instance={release}", "-o", "json"],
        text=True,
    )
)["items"]
names = {pod["metadata"]["name"] for pod in pods}
events = json.loads(
    subprocess.check_output(
        base + ["get", "events", "--field-selector", "type=Warning", "-o", "json"],
        text=True,
    )
)["items"]
warnings = [
    event
    for event in events
    if event.get("involvedObject", {}).get("name") in names
]
import time

selector = f"app.kubernetes.io/instance={release}"

def verify_pods():
    current = json.loads(
        subprocess.check_output(
            base + ["get", "pods", "-l", selector, "-o", "json"],
            text=True,
        )
    )["items"]

    if len(current) != 2:
        raise SystemExit("Unexpected deployed pod count")

    for pod in current:
        name = pod["metadata"]["name"]
        status = pod["status"]
        containers = status.get("containerStatuses", [])
        ready = any(
            condition.get("type") == "Ready"
            and condition.get("status") == "True"
            for condition in status.get("conditions", [])
        )

        if (
            status["phase"] != "Running"
            or not ready
            or not containers
            or pod["metadata"].get("deletionTimestamp")
            or any(
                not c["ready"] or c["restartCount"] != 0
                for c in containers
            )
        ):
            raise SystemExit(f"Pod health acceptance failed: {name}")

    return {pod["metadata"]["uid"] for pod in current}

def verify_warnings():
    events = json.loads(
        subprocess.check_output(
            base + ["get", "events", "--field-selector",
                    "type=Warning", "-o", "json"],
            text=True,
        )
    )["items"]

    for event in events:
        if event.get("involvedObject", {}).get("uid") not in expected:
            continue

        reason = event.get("reason", "Warning")
        message = event.get("message", "")

        recovered_probe = (
            reason == "Unhealthy"
            and message.startswith(
                ("Startup probe failed:", "Readiness probe failed:")
            )
        )

        if not recovered_probe:
            raise SystemExit(
                f"Unexpected warning: {reason}: {message}"
            )

expected = verify_pods()

print("Verifying sustained application health for 30 seconds...", flush=True)

for sample in range(7):
    if sample:
        time.sleep(5)

    if verify_pods() != expected:
        raise SystemExit("Pod replacement during health acceptance")

    verify_warnings()

    print(f"PASS: health sample {sample + 1}/7", flush=True)

print("PASS: sustained readiness and zero container restarts")
print("Recovered startup/readiness warnings are non-blocking")
PY
"${K[@]}" -n "$RS_NAMESPACE" get deploy,pods,svc,pvc -o wide
