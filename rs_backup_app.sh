#!/usr/bin/env bash
# Encrypted off-node SQLite and PVC backup with isolated restore verification.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
usage() { echo 'Usage: ./rs_backup_app.sh [--help|--status|--sqlite-only]'; }
[[ ${1:-} == --status ]] && { echo "Backup directory: ${RS_BACKUP_DIR:-${RS_STATE_ROOT:-$HOME/.local/state/roguespyder}/backups}"; exit 0; }
[[ ${1:-} == --help ]] && { usage; exit 0; }
[[ $# -le 1 && ( $# == 0 || $1 == --sqlite-only ) ]] || { usage >&2; exit 2; }
config=${RS_OPS_CONFIG:-$HOME/.config/roguespyder/ops.env}
if [[ -r "$config" ]]; then [[ $(stat -c '%a' "$config") == 600 ]] || { echo 'Config must be mode 600.' >&2; exit 2; }; set -a; source "$config"; set +a; fi
for x in kubectl gpg python3 tar sha256sum; do command -v "$x" >/dev/null || { echo "Missing $x" >&2; exit 127; }; done
: "${RS_KUBE_CONTEXT:?missing RS_KUBE_CONTEXT}" "${RS_NAMESPACE:?missing RS_NAMESPACE}" "${RS_RELEASE:?missing RS_RELEASE}"
state=${RS_STATE_ROOT:-$HOME/.local/state/roguespyder}; out=${RS_BACKUP_DIR:-$state/backups}
mkdir -p -m 700 "$out" "$state/locks"; exec 9>"$state/locks/backup.lock"; flock -n 9 || exit 75
work=$(mktemp -d "/dev/shm/rs-backup.XXXXXXXX")
cleanup() { find "$work" -xdev -depth -delete 2>/dev/null || true; }
trap cleanup EXIT INT TERM HUP
pod=$(kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" get pods -l "app.kubernetes.io/instance=$RS_RELEASE,app.kubernetes.io/component=backend" -o jsonpath='{.items[?(@.status.phase=="Running")].metadata.name}' | awk '{print $1}')
[[ -n "$pod" ]] || { echo 'No running backend pod.' >&2; exit 1; }
pvc=$(kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" get deployment "ops-$RS_RELEASE-backend" -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); x=[v["persistentVolumeClaim"]["claimName"] for v in d["spec"]["template"]["spec"]["volumes"] if "persistentVolumeClaim" in v]; assert len(x)==1; print(x[0])')
revision=$(kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" get deployment "ops-$RS_RELEASE-backend" -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
# The established deployment supports SQLite in /data; online backup is performed in the pod.
kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" exec "$pod" -- python -c 'import sqlite3; from pathlib import Path; p=next(Path("/data").glob("*.sqlite")); s=sqlite3.connect(f"file:{p}?mode=ro",uri=True); d=sqlite3.connect("/tmp/rs-online-backup.sqlite"); s.backup(d); d.close(); s.close()'
kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" cp "$pod:/tmp/rs-online-backup.sqlite" "$work/database.sqlite"
kubectl --context "$RS_KUBE_CONTEXT" -n "$RS_NAMESPACE" exec "$pod" -- rm -f /tmp/rs-online-backup.sqlite
[[ -s "$work/database.sqlite" ]] || { echo 'Database extraction incomplete.' >&2; exit 1; }
python3 - "$work/database.sqlite" "$work/table-counts.json" <<'PY'
import json,sqlite3,sys
c=sqlite3.connect(sys.argv[1]); assert c.execute('PRAGMA integrity_check').fetchone()==('ok',)
counts={}
for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'"):
 q='"'+t.replace('"','""')+'"'; counts[t]=c.execute('select count(*) from '+q).fetchone()[0]
open(sys.argv[2],'w').write(json.dumps(counts,sort_keys=True)); c.close()
PY
scope=sqlite-only
if [[ ${1:-} != --sqlite-only ]]; then
  # PVC-level capture is deliberately delegated to a CSI snapshot export only when configured.
  [[ -n ${RS_PVC_BACKUP_COMMAND:-} ]] || { echo 'Full PVC backup is required by the deployment gate; set RS_PVC_BACKUP_COMMAND to an approved off-node snapshot/export command or use --sqlite-only for explicitly limited evidence.' >&2; exit 3; }
  bash -c "$RS_PVC_BACKUP_COMMAND" >"$work/pvc.tar"
  tar -tf "$work/pvc.tar" >/dev/null
  scope=sqlite-and-pvc
fi
stamp=$(date -u +%Y%m%dT%H%M%SZ); plain="$work/backup.tar"; encrypted="$out/app-$stamp.tar.gpg"
manifest="$work/receipt.json"
python3 - "$manifest" "$revision" "$pvc" "$scope" "$stamp" "$work" <<'PY'
import hashlib,json,sys
from pathlib import Path
p,r,pvc,scope,stamp,w=sys.argv[1:]; db=Path(w)/'database.sqlite'; counts=Path(w)/'table-counts.json'
data={'schema':1,'status':'complete','source_deployment_revision':r,'pvc':pvc,'scope':scope,'timestamp_utc':stamp,'database_sha256':hashlib.sha256(db.read_bytes()).hexdigest(),'table_counts':__import__('json').loads(counts.read_text())}
Path(p).write_text(json.dumps(data,sort_keys=True)+'\n')
PY
files=(database.sqlite table-counts.json receipt.json); [[ $scope == sqlite-only ]] || files+=(pvc.tar)
tar -C "$work" -cf "$plain" "${files[@]}"
gpg --batch --yes --symmetric --cipher-algo AES256 --output "$encrypted" "$plain"
gpg --batch --quiet --decrypt "$encrypted" >"$work/verify.tar"
cmp -s "$plain" "$work/verify.tar" || { rm -f "$encrypted"; echo 'Encrypted backup verification failed.' >&2; exit 1; }
mkdir "$work/restore"; tar -xf "$work/verify.tar" -C "$work/restore"
python3 - "$work/restore/database.sqlite" "$work/restore/table-counts.json" <<'PY'
import json,sqlite3,sys
c=sqlite3.connect(sys.argv[1]); assert c.execute('PRAGMA integrity_check').fetchone()==('ok',)
expected=json.load(open(sys.argv[2])); actual={}
for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'"):
 q='"'+t.replace('"','""')+'"'; actual[t]=c.execute('select count(*) from '+q).fetchone()[0]
assert actual==expected; c.close()
PY
cp "$work/restore/receipt.json" "$encrypted.json"
chmod 600 "$encrypted" "$encrypted.json"
echo "Backup and isolated restore verified: $encrypted"
