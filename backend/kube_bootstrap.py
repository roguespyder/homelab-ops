"""Operator-only external Kubernetes discovery credential bootstrap."""

import argparse
import base64
import json
import os
import re
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from app.discovery.providers.kube_auth import Connection, session


def require(condition):
    if not condition:
        raise ValueError


def kubectl(args, *command):
    result = subprocess.run(
        ["kubectl", f"--kubeconfig={args.source}", f"--context={args.context}", *command],
        stdin=subprocess.DEVNULL,
        env={**os.environ, "KUBECTL_KUBERC": "false"},
        capture_output=True,
        timeout=30,
        check=True,
    )
    return json.loads(result.stdout)


def selected_cluster(args):
    # Inspect only the explicitly selected context. Never run plugins or flatten keys.
    doc = kubectl(args, "config", "view", "--minify", "--raw", "-o", "json")
    (context,) = doc["contexts"]
    (cluster,) = doc["clusters"]
    (user,) = doc["users"]
    require(context["name"] == args.context)
    selected_namespace = context["context"].get("namespace")
    require(selected_namespace is None or selected_namespace == args.namespace)
    require(context["context"]["cluster"] == cluster["name"])
    require(context["context"]["user"] == user["name"])
    auth = user["user"]
    require(set(auth) in ({"token"}, {"client-certificate-data", "client-key-data"}))
    require(all(auth.values()))
    data = cluster["cluster"]
    require(set(data) == {"server", "certificate-authority-data"})
    # OpenSSL tolerates unrelated PEM blocks. Never carry them into the output.
    pem = base64.b64decode(data["certificate-authority-data"], validate=True)
    require(
        re.fullmatch(
            rb"(?:\s*-----BEGIN CERTIFICATE-----[a-zA-Z0-9+/=\s]+-----END CERTIFICATE-----\s*)+",
            pem,
        )
    )
    return data


def private(path, mode):
    info = path.lstat()
    require(info.st_uid == os.getuid() and info.st_mode == mode)


def write(path, data):
    with path.open("x") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(data, stream)
        stream.flush()
        os.fsync(stream.fileno())


def provision(args):
    for label in (args.namespace, args.account):
        require(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label))
    require(args.context.strip() and args.source.is_absolute() and args.source.is_file())
    require(re.fullmatch(r"[1-9][0-9]{0,6}[smh]", args.duration))
    out = args.output
    require(out.is_absolute() and out == out.resolve())
    require(not any((p / ".git").exists() for p in out.parents))
    private(out.parent, stat.S_IFDIR | 0o700)
    target = out / "kubeconfig"
    manifest = out / "clusters.json"
    identity = f"{args.namespace}/{args.account}"
    connection = Connection(
        id=args.id, name=args.name, mode="kubeconfig", file=target, context=identity
    )
    entries = [connection.model_dump(mode="json", exclude_none=True)]
    if args.renew:
        private(out, stat.S_IFDIR | 0o700)
        for path in (target, manifest):
            private(path, stat.S_IFREG | 0o600)
            require(not path.samefile(args.source))
        require(json.loads(manifest.read_bytes()) == entries)
    else:
        require(not out.exists())

    cluster = selected_cluster(args)
    credential = {"token": "placeholder"}
    config = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": identity,
        "clusters": [{"name": identity, "cluster": cluster}],
        "contexts": [{"name": identity, "context": {"cluster": identity, "user": identity}}],
        "users": [{"name": identity, "user": credential}],
    }
    if args.renew:
        old = json.loads(target.read_bytes())
        old["users"][0]["user"]["token"] = "placeholder"
        require(old == config)

    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir(mode=0o700)
        candidate = stage / target.name
        check = connection.model_copy(update={"file": candidate})
        # Reuse the provider's TLS and credential checks without sending a request.
        write(candidate, config)
        with session(check):
            pass
        candidate.unlink()
        status = kubectl(
            args,
            f"--namespace={args.namespace}",
            "create",
            "token",
            args.account,
            f"--duration={args.duration}",
            "-o",
            "json",
        )["status"]
        expires = datetime.fromisoformat(status["expirationTimestamp"])
        require(expires > datetime.now(UTC))
        credential["token"] = status["token"]
        write(candidate, config)
        with session(check):
            pass
        if args.renew:
            candidate.replace(target)
        else:
            write(stage / manifest.name, entries)
            stage.rename(out)
    return expires


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("context", "namespace", "account", "id", "name"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duration", default="1h")
    parser.add_argument("--renew", action="store_true")
    args = parser.parse_args(argv)
    try:
        expires = provision(args)
    except Exception:
        print(
            "Bootstrap failed. Check paths, identity, TLS and TokenRequest access.", file=sys.stderr
        )
        return 1
    print("Credential expires", expires.isoformat())
    return 0


if __name__ == "__main__":
    sys.exit(main())
