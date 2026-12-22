"""Build and distribute private images from validated canonical source."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path


def run(*args):
    return subprocess.check_output(args, text=True).strip()


CANONICAL = "roguespyder/homelab-ops"
SERVICES = ("backend", "frontend")


def api(path, token=None):
    request = urllib.request.Request(
        "https://api.github.com/" + path,
        headers={"Authorization": "Bearer " + (token or os.environ["GH_TOKEN"])},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def validate(repo, sha):
    if (
        repo != CANONICAL
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REF") != "refs/heads/main"
    ):
        raise ValueError("Canonical main workflow dispatch required")
    base = "repos/" + repo
    metadata = api(base)
    if metadata.get("full_name") != repo or api(base + "/commits/main")["sha"] != sha:
        raise ValueError("Canonical main at the checked revision required")
    for workflow in ("backend-validation", "frontend-validation", "containers"):
        for _ in range(60):
            runs = api(
                f"{base}/actions/workflows/{workflow}.yml/runs?event=push&head_sha={sha}&branch=main"
            )["workflow_runs"]
            if runs and runs[0].get("conclusion") is not None:
                break
            time.sleep(10)
        if (
            not runs
            or runs[0].get("conclusion") != "success"
            or runs[0].get("head_sha") != sha
            or runs[0].get("event") != "push"
            or runs[0].get("head_branch") != "main"
        ):
            raise ValueError("Required push validation missing: " + workflow)
    return metadata


def verify_package(path, package, expected_repo):
    info = api(path, token=os.environ.get("PACKAGE_METADATA_TOKEN"))
    owner = info.get("owner") or {}
    linked = info.get("repository") or {}
    if (
        info.get("name") != package
        or info.get("visibility") != "private"
        or not expected_repo.get("id")
        or not expected_repo.get("owner", {}).get("id")
        or owner.get("id") != expected_repo["owner"]["id"]
        or owner.get("login") != "roguespyder"
        or linked.get("id") != expected_repo["id"]
        or linked.get("full_name") != CANONICAL
    ):
        raise ValueError(
            f"{package}: private package identity or association unverified"
        )


def evidence_destination():
    repo = os.environ.get("EVIDENCE_REPOSITORY", "")
    token = os.environ.get("EVIDENCE_TOKEN")
    if (
        not token
        or not re.fullmatch(r"roguespyder/[A-Za-z0-9_.-]+", repo)
        or repo == CANONICAL
    ):
        raise ValueError("Dedicated private evidence repository and token required")
    info = api("repos/" + repo, token=token)
    if (
        info.get("full_name") != repo
        or info.get("private") is not True
        or info.get("visibility") != "private"
        or not info.get("permissions", {}).get("push")
    ):
        raise ValueError("Private writable evidence repository required")
    return repo, token


def stage_evidence(root, reports, sha, version):
    repo, token = evidence_destination()
    archive = root / "release-evidence.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        for file in sorted(reports.iterdir()):
            bundle.add(file, arcname=file.name)
    env = {**os.environ, "GH_TOKEN": token}
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            version,
            str(archive),
            "--repo",
            repo,
            "--title",
            version,
            "--notes",
            "Source revision " + sha,
            "--prerelease",
            "--draft",
        ],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(layout, sha, version):
    def blob(item):
        value = item["digest"]
        if not re.fullmatch("sha256:[0-9a-f]{64}", value):
            raise ValueError
        file = layout / "blobs" / "sha256" / value[7:]
        if digest(file) != value:
            raise ValueError("Digest mismatch")
        return json.loads(file.read_bytes())

    (descriptor,) = json.loads((layout / "index.json").read_text())["manifests"]
    manifests = blob(descriptor)["manifests"]
    (image,) = [
        m for m in manifests if m.get("platform", {}).get("architecture") == "amd64"
    ]
    labels = blob(blob(image)["config"])["config"]["Labels"]
    if (
        labels["org.opencontainers.image.revision"] != sha
        or labels["org.opencontainers.image.version"] != version
    ):
        raise ValueError("Invalid image labels")
    for entry in manifests:
        print(
            "OCI reference",
            entry.get("annotations", {}).get("vnd.docker.reference.digest"),
            image["digest"],
        )
        if (
            entry.get("annotations", {}).get("vnd.docker.reference.digest")
            == image["digest"]
        ):
            for layer in blob(entry)["layers"]:
                print("OCI evidence", layer["mediaType"])
                if layer.get("mediaType") == "application/vnd.in-toto+json":
                    statement = blob(layer)
                    print(
                        "Subject",
                        statement["predicateType"],
                        [s["digest"] for s in statement["subject"]],
                    )
                    if statement["predicateType"].startswith(
                        "https://slsa.dev/provenance/"
                    ) and any(
                        s["digest"].get("sha256") == image["digest"][7:]
                        for s in statement["subject"]
                    ):
                        return descriptor["digest"], image["digest"]
    raise ValueError("No matching BuildKit provenance")


def build(root, repo, sha, version):
    for service in ("backend", "frontend"):
        layout = root / service
        subprocess.run(
            [
                "docker",
                "buildx",
                "build",
                "--platform",
                "linux/amd64",
                "--provenance=mode=min",
                "--tag",
                f"ghcr.io/{repo.lower()}-{service}:sha-{sha}",
                "--label",
                "org.opencontainers.image.source=https://github.com/" + repo,
                "--label",
                "org.opencontainers.image.revision=" + sha,
                "--label",
                "org.opencontainers.image.version=" + version,
                "--output",
                f"type=oci,tar=false,dest={layout}",
                service,
            ],
            check=True,
        )
        print(service, inspect(layout, sha, version))


def publish(root, repo, sha, version):
    expected_repo = validate(repo, sha)
    evidence_destination()
    owner, name = repo.lower().split("/")
    reports = root / "reports"
    manifest = {
        "revision": sha,
        "version": version,
        "run_id": os.environ["GITHUB_RUN_ID"],
        "images": {},
    }
    ctl = root / "regctl"
    if (
        digest(ctl)
        != "sha256:5d29de7d03b04b50e03d7504bf57430d0d0cb434ffa126989b09960f1b0180e4"
    ):
        raise ValueError("regctl checksum")
    for service in SERVICES:
        package = name + "-" + service
        verify_package(
            f"users/{owner}/packages/container/{package}", package, expected_repo
        )
    subprocess.run(
        [
            "docker",
            "login",
            "ghcr.io",
            "-u",
            os.environ["GITHUB_ACTOR"],
            "--password-stdin",
        ],
        input=os.environ["GH_TOKEN"],
        text=True,
        check=True,
    )
    prepared = []
    for service in SERVICES:
        package = name + "-" + service
        remote = f"ghcr.io/{owner}/{package}"
        path = f"users/{owner}/packages/container/{package}"
        layout = root / service
        index, platform = inspect(layout, sha, version)
        tags = run(ctl, "tag", "ls", remote).splitlines()
        for tag in ("sha-" + sha, version):
            if tag in tags and run(ctl, "image", "digest", remote + ":" + tag) != index:
                raise ValueError("Immutable tag conflict")
        prepared.append((service, package, remote, path, layout, index, platform))
    for service, _, remote, _, _, index, platform in prepared:
        manifest["images"][service] = {
            "repository": remote,
            "digest": index,
            "linux_amd64": platform,
        }
    for service in (*SERVICES, "dependencies"):
        for suffix in ("spdx.json", "grype.json"):
            report = reports / f"{service}.{suffix}"
            if not report.is_file() or not report.stat().st_size:
                raise ValueError("Required release evidence missing")
    (reports / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    notes = run("git", "log", "-10", "--format=- %s (%h)", sha)
    (reports / "notes.md").write_text("# " + version + "\n\n" + notes + "\n")
    (reports / "SHA256SUMS").write_text(
        "".join(
            digest(p)[7:] + "  " + p.name + "\n"
            for p in sorted(reports.iterdir())
            if p.name != "SHA256SUMS"
        )
    )

    stage_evidence(root, reports, sha, version)
    expected_repo = validate(repo, sha)
    for _, package, _, path, _, _, _ in prepared:
        verify_package(path, package, expected_repo)
    for service, package, remote, path, layout, index, platform in prepared:
        tags = run(ctl, "tag", "ls", remote).splitlines()
        for tag in ("sha-" + sha, version):
            target = remote + ":" + tag
            if tag not in tags:
                run(
                    ctl,
                    "image",
                    "copy",
                    "ocidir://" + str(layout) + "@" + index,
                    target,
                )
            if run(ctl, "image", "digest", target) != index:
                raise ValueError("Immutable tag conflict")
            verify_package(path, package, expected_repo)
        print(service, remote + "@" + index, "private")
    evidence_repo, token = evidence_destination()
    subprocess.run(
        ["gh", "release", "edit", version, "--repo", evidence_repo, "--draft=false"],
        env={**os.environ, "GH_TOKEN": token},
        check=True,
        stdout=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    version = os.environ["VERSION"]
    if not re.fullmatch(
        r"v0\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(?:alpha|beta|rc)\.[1-9]\d*)?", version
    ):
        raise ValueError("Only pre-1.0 semantic versions allowed")
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = os.environ["GITHUB_SHA"]
    root = Path(os.environ["RUNNER_TEMP"])
    if sha != os.environ["EXPECTED_REVISION"]:
        raise ValueError("Dispatch revision does not match checked out source")
    chart = Path("deploy/helm/ops/Chart.yaml").read_text()
    if f'appVersion: "{version}"' not in chart.splitlines():
        raise ValueError("Release version must equal chart appVersion")
    if sys.argv[1] == "check":
        validate(repo, sha)
    elif sys.argv[1] == "build":
        build(root, repo, sha, version)
    elif (
        sys.argv[1] == "publish"
        and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("GITHUB_REF") == "refs/heads/main"
    ):
        publish(root, repo, sha, version)
    else:
        raise ValueError
