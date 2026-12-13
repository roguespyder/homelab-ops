#!/usr/bin/env bash
# Run on the operator host after a live discovery rollout.
set -euo pipefail
namespace=${1:?namespace required}
release=${2:?release required}
k=(kubectl --namespace "$namespace")
for part in backend frontend; do
    deployment="deployment/ops-$release-$part"
    test "$("${k[@]}" get "$deployment" -o jsonpath='{.spec.replicas}')" = 1
    "${k[@]}" rollout status "$deployment" --timeout=120s
done
"${k[@]}" exec "deployment/ops-$release-backend" -- python -c '
import os
from pathlib import Path
import urllib.request

assert os.getuid() == os.getgid() == 10001
root = Path("/run/secrets")
sa = Path("/var/run/secrets/kubernetes.io/serviceaccount")
assert sa.samefile(root / "kubernetes.io/serviceaccount")
for path in (root / "api_token", sa / "token", sa / "ca.crt"):
    info = path.stat()
    assert info.st_dev == root.stat().st_dev
    assert info.st_mode & 0o777 in (0o400, 0o440)
    assert info.st_size and os.access(path, os.R_OK)
    print(path.name, info.st_uid, info.st_gid, oct(info.st_mode & 0o777))
assert not (root / "browser_password").exists()
urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=3).close()
'
"${k[@]}" exec "deployment/ops-$release-frontend" -- node -e '
const fs = require("node:fs")
for (const file of ["api_token", "browser_password"])
    fs.accessSync("/run/secrets/" + file, fs.constants.R_OK)
if (fs.existsSync("/var/run/secrets/kubernetes.io")) process.exit(1)
'
