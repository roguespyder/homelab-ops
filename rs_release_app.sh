#!/usr/bin/env bash
# Deterministic source merge and optional private release orchestration.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
usage() { cat <<'HELP'
Usage: ./rs_release_app.sh [--status|--resume|--merge-only|--publish]

Default starts or resumes the release transaction. --status reports durable
state; --resume continues it; --merge-only stops after checked main merge;
--publish also dispatches and verifies the existing private-release workflow.
Requires a current successful --full validation receipt for the exact feature
commit. State and logs live under $HOME/.local/state/roguespyder/releases.
HELP
}
mode=${1:---resume}
[[ $# -le 1 ]] || { usage >&2; exit 2; }
case "$mode" in --help) usage; exit 0;; --status|--resume|--merge-only|--publish);; *) usage >&2; exit 2;; esac
state_root=${RS_STATE_ROOT:-$HOME/.local/state/roguespyder}
mkdir -p -m 700 "$state_root/releases" "$state_root/locks"
state_dir="$state_root/releases/$(git -C "$ROOT" branch --show-current | tr '/ ' '__')"
mkdir -p -m 700 "$state_dir"
exec 9>"$state_root/locks/release.lock"
flock -n 9 || { echo 'Another release operation holds the lock.' >&2; exit 75; }
state="$state_dir/state.json"
if [[ "$mode" == --status ]]; then
    [[ -f "$state" ]] && cat "$state" || echo 'No release state.'
    exit 0
fi
branch=$(git -C "$ROOT" branch --show-current)
[[ "$branch" == feature/* || ( ( "$mode" == --publish || "$mode" == --resume ) && "$branch" == main ) ]] || { echo 'Run from the feature branch, or use --publish from synchronized main.' >&2; exit 2; }
[[ "$mode" != --publish || "$branch" == main ]] || { echo "Publication requires synchronized main." >&2; exit 2; }
sha=$(git -C "$ROOT" rev-parse HEAD)
[[ -z $(git -C "$ROOT" status --porcelain) ]] || { echo 'Working tree must be clean.' >&2; exit 2; }
if [[ "$branch" != main ]]; then
receipt_dir=${RS_VALIDATION_LOG_DIR:-$HOME/.local/state/roguespyder/validation}
receipt=$(find "$receipt_dir" -maxdepth 1 -type f -name "validation-${sha}-*.json" -print 2>/dev/null | sort | tail -1)
[[ -n "$receipt" ]] || { echo 'No full validation receipt for HEAD.' >&2; exit 3; }
python3 - "$receipt" "$sha" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
if r.get('status')!='passed' or r.get('mode')!='--full' or r.get('commit')!=sys.argv[2]:
    raise SystemExit('Full validation receipt is stale, failed, or bound to another commit')
PY
fi
write_state() { python3 - "$state" "$sha" "$branch" "$1" "${2:-}" <<'PY'
import json,os,sys,tempfile
path,sha,branch,stage,run=sys.argv[1:]
data={'schema':1,'source_commit':sha,'branch':branch,'stage':stage,'workflow_run_id':run or None}
fd,tmp=tempfile.mkstemp(dir=os.path.dirname(path),prefix='.state-')
with os.fdopen(fd,'w') as f: json.dump(data,f,sort_keys=True); f.write('\n')
os.chmod(tmp,0o600); os.replace(tmp,path)
PY
}
if [[ -f "$state" && "$branch" != main ]]; then
    python3 - "$state" "$sha" <<'PY'
import json,sys
if json.load(open(sys.argv[1])).get('source_commit') != sys.argv[2]: raise SystemExit('Existing state belongs to another commit; start a new transaction')
PY
fi
base=$(git -C "$ROOT" merge-base "$sha" origin/main 2>/dev/null || true)
[[ -n "$base" ]] || { echo 'Fetch origin/main before release.' >&2; exit 3; }
if [[ "$branch" != main && ( "$mode" == --resume || "$mode" == --merge-only ) ]]; then
    git -C "$ROOT" fetch origin main
    baseline=$(git -C "$ROOT" rev-parse origin/main)
    [[ "$base" == "$baseline" ]] || { echo 'Feature branch is not based on current origin/main.' >&2; exit 3; }
    git -C "$ROOT" push -u origin "$branch"
    pr=$(gh pr list --repo roguespyder/homelab-ops --head "$branch" --json number,state --jq '.[] | select(.state=="OPEN") | .number' | head -1)
    if [[ -z "$pr" ]]; then gh pr create --repo roguespyder/homelab-ops --base main --head "$branch" --title "$(git -C "$ROOT" log -1 --format=%s)" --body "Full validation receipt is bound to $sha." >/dev/null; pr=$(gh pr list --repo roguespyder/homelab-ops --head "$branch" --json number --jq '.[0].number'); fi
    write_state pr "$pr"
    gh pr checks "$pr" --repo roguespyder/homelab-ops --watch
    gh pr merge "$pr" --repo roguespyder/homelab-ops --squash --delete-branch=false
    git -C "$ROOT" fetch origin main
    git -C "$ROOT" switch main
    git -C "$ROOT" pull --ff-only origin main
    merged=$(git -C "$ROOT" rev-parse HEAD)
    gh pr view "$pr" --repo roguespyder/homelab-ops --json mergeCommit --jq '.mergeCommit.oid' | grep -Fx "$merged" >/dev/null
    write_state merged "$pr"
fi
[[ "$mode" == --merge-only ]] && exit 0
if [[ "$mode" == --publish || "$mode" == --resume ]]; then
    [[ "$branch" != main ]] || merged=$sha
    chart=$(git -C "$ROOT" show "$merged:deploy/helm/ops/Chart.yaml")
    app=$(printf '%s\n' "$chart" | sed -n 's/^appVersion: *"\{0,1\}\([^" ]*\).*/\1/p')
    git -C "$ROOT" fetch origin main
    [[ $(git -C "$ROOT" rev-parse origin/main) == "$merged" && $(git -C "$ROOT" rev-parse HEAD) == "$merged" ]] || { echo 'Synchronize main before publication.' >&2; exit 3; }
    config=${RS_OPS_CONFIG:-$HOME/.config/roguespyder/ops.env}
    if [[ -r "$config" ]]; then
        [[ $(stat -c '%a' "$config") == 600 ]] || { echo 'Config must be mode 600.' >&2; exit 2; }
        source "$config"
    fi
    : "${RS_EVIDENCE_REPOSITORY:?set RS_EVIDENCE_REPOSITORY}"
    transaction="$state_root/releases/$app-$merged"
    mkdir -p -m 700 "$transaction"
    marker="$transaction/dispatch"
    if [[ ! -f "$marker" ]]; then
        # Unique run name binds the workflow inputs and survives lost dispatch responses.
        nonce=$(python3 -c 'import uuid; print(uuid.uuid4())')
        printf '%s\n' "$nonce" > "$marker.tmp"
        mv "$marker.tmp" "$marker"
        gh workflow run private-release.yml --repo roguespyder/homelab-ops --ref main -f "version=$app" -f "revision=$merged" -f "transaction=$nonce"
    fi
    nonce=$(cat "$marker")
    run=''
    for ((attempt=0; attempt<60; attempt++)); do
        runs=$(gh run list --repo roguespyder/homelab-ops --workflow private-release.yml --branch main --event workflow_dispatch --limit 100 --json databaseId,headSha,displayTitle)
        run=$(python3 - "$merged" "$app" "$nonce" "$runs" <<'PYRUN'
import json,sys
sha,version,nonce,raw=sys.argv[1:]
matches=[r for r in json.loads(raw) if r["displayTitle"] == f"Private {version} {sha} {nonce}"]
if len(matches)>1 or any(r["headSha"]!=sha for r in matches):
    raise SystemExit("Ambiguous or incorrect release workflow identity")
if matches:
    print(matches[0]["databaseId"])
PYRUN
)
        [[ -z "$run" ]] || break
        sleep 10
    done
    [[ -n "$run" ]] || { echo "Run registration pending or dispatch failed; inspect Actions for transaction $nonce before resuming." >&2; exit 4; }
    sha=$merged
    branch=main
    state="$state_root/releases/main/state.json"
    mkdir -p -m 700 "$(dirname "$state")"
    write_state publishing "$run"
    gh run watch "$run" --repo roguespyder/homelab-ops --exit-status
    evidence="$state_root/releases/evidence-$run"
    mkdir -p -m 700 "$evidence"
    gh release download "$app" --repo "$RS_EVIDENCE_REPOSITORY" --pattern release-evidence.tar.gz --clobber --dir "$evidence"
    python3 - "$evidence" "$merged" "$app" "$run" <<'PYVERIFY'
import hashlib,json,sys,tarfile
from pathlib import Path
directory=Path(sys.argv[1])
with tarfile.open(directory/"release-evidence.tar.gz") as archive:
    archive.extractall(directory, filter="data")
checks={}
for line in (directory/"SHA256SUMS").read_text().splitlines():
    checksum,name=line.split("  ",1)
    if Path(name).name!=name or name in checks:
        raise SystemExit("Invalid evidence checksum entry")
    checks[name]=checksum
    if hashlib.sha256((directory/name).read_bytes()).hexdigest()!=checksum:
        raise SystemExit("Evidence checksum mismatch: "+name)
required={"manifest.json","notes.md"} | {f"{s}.{suffix}" for s in ("backend","frontend","dependencies") for suffix in ("grype.json","spdx.json")}
if not required <= checks.keys():
    raise SystemExit("Required evidence missing from checksums")
manifest=json.loads((directory/"manifest.json").read_text())
if (manifest["revision"],manifest["version"],str(manifest["run_id"]))!=tuple(sys.argv[2:]):
    raise SystemExit("Evidence identity mismatch")
PYVERIFY
    write_state evidence "$run"
    printf 'RS_ARTIFACT_DIR=%s\nRS_RELEASE_RUN_ID=%s\n' "$evidence" "$run"
fi
