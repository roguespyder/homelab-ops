"""Fetch pinned Linux amd64 scanners and scan only staged inputs."""

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SCANNERS = [
    (
        "anchore/grype",
        "0.122.1",
        "amd64",
        "f1ba7e2917ee1395618de20a98da0aa7c0fb1788927797651047c50502a37538",
    ),
    (
        "anchore/syft",
        "1.57.2",
        "amd64",
        "ad92bd3ec1b94a3df01d4d0aec199afa9c42b72e86da436ff5f837914d32706b",
    ),
    (
        "gitleaks/gitleaks",
        "8.30.1",
        "x64",
        "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    ),
]


def tools(folder):
    for repo, version, arch, digest in SCANNERS:
        name = repo.split("/")[1]
        filename = f"{name}_{version}_linux_{arch}.tar.gz"
        data = subprocess.check_output(
            [
                "curl",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "-fsSL",
                "--max-time",
                "180",
                "--retry",
                "2",
                f"https://github.com/{repo}/releases/download/v{version}/{filename}",
            ]
        )
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Invalid scanner digest")
        archive = folder / filename
        archive.write_bytes(data)
        with tarfile.open(archive) as tar:
            member = tar.getmember(name)
            if not member.isfile():
                raise ValueError
            tar.extract(member, path=folder, filter="data")
        archive.unlink()


def scan(folder, report):
    env = {
        **os.environ,
        "GRYPE_CHECK_FOR_APP_UPDATE": "false",
        "SYFT_CHECK_FOR_APP_UPDATE": "false",
        "SYFT_JAVASCRIPT_INCLUDE_DEV_DEPENDENCIES": "true",
        "GRYPE_DB_CACHE_DIR": str(folder / "db"),
    }

    def run(*args):
        subprocess.run([folder / args[0], *args[1:]], env=env, check=True, cwd=folder)

    with tempfile.TemporaryDirectory() as temp:
        tracked = Path(temp)
        subprocess.run(
            ["git", "checkout-index", "--all", "--prefix", temp + "/"], check=True
        )
        run("gitleaks", "dir", "--redact", "--no-banner", tracked)
    deps = folder / "dependencies"
    deps.mkdir(exist_ok=True)
    for src, target in [
        ("backend/requirements-dev.lock", "requirements.txt"),
        ("frontend/package-lock.json", "package-lock.json"),
    ]:
        (deps / target).write_bytes(Path(src).read_bytes())
    violations = set()
    for service in ["dependencies", "backend", "frontend"]:
        image = service + ".spdx.json"
        sbom = report / image
        source = (
            "dir:" + str(deps)
            if service == "dependencies"
            else os.environ.get("OPS_SCAN_MODE", "docker:")
            + os.environ["OPS_SCAN_" + service.upper()]
        )
        run("syft", "scan", source, "-q", "-o", "spdx-json=" + str(sbom))
        if not json.loads(sbom.read_text())["packages"]:
            raise ValueError("Empty SBOM")
        result = report / (service + ".grype.json")
        run("grype", "sbom:" + str(sbom), "-q", "-o", "json", "--file", result)
        matches = json.loads(result.read_text())["matches"]
        print(service, len(matches), "advisory matches", flush=True)
        for match in matches:
            v = match["vulnerability"]
            if v["severity"] == "Critical" or (
                v["severity"] == "High"
                and v.get("fix", {}).get("state") not in {"wont-fix", "not-fixed"}
            ):
                violations.add(
                    (service, match["artifact"]["name"], v["id"], v["severity"])
                )
    if violations:
        for finding in sorted(violations):
            print(*finding)
        raise SystemExit("Critical or unresolved high vulnerabilities")


if __name__ == "__main__":
    directory = Path(sys.argv[2]).resolve()
    directory.mkdir(exist_ok=True, parents=True)
    if sys.argv[1] == "tools":
        tools(directory)
    elif sys.argv[1] == "scan":
        scan(directory, Path(sys.argv[3]).resolve())
    else:
        raise ValueError
