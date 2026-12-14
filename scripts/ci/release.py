"""Private build and distribution. The publish step alone receives a registry token."""

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def api(path, optional=False):
    request = urllib.request.Request(
        "https://api.github.com/" + path,
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if optional and exc.code == 404:
            return None
        raise


def validate(repo, sha):
    base = "repos/" + repo
    if not api(base)["private"] or api(base + "/commits/main")["sha"] != sha:
        raise ValueError("Private main at the checked revision required")
    for workflow in ("backend-validation", "frontend-validation", "containers"):
        runs = api(
            f"{base}/actions/workflows/{workflow}.yml/runs?event=push&head_sha={sha}&branch=main"
        )["workflow_runs"]
        if not runs or runs[0]["conclusion"] != "success" or runs[0]["head_sha"] != sha:
            raise ValueError("Required push validation missing: " + workflow)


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
    validate(repo, sha)
    owner, name = repo.lower().split("/")
    reports = root / "reports"
    manifest = {"revision": sha, "version": version, "images": {}}
    ctl = root / "regctl"
    if (
        digest(ctl)
        != "sha256:5d29de7d03b04b50e03d7504bf57430d0d0cb434ffa126989b09960f1b0180e4"
    ):
        raise ValueError("regctl checksum")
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
    for service in ("backend", "frontend"):
        package = name + "-" + service
        remote = f"ghcr.io/{owner}/{package}"
        path = f"users/{owner}/packages/container/{package}"
        info = api(path, optional=True)
        if info is not None:
            # Package metadata can differ between user and workflow tokens.
            # Verify the immutable repository ID rather than display names.
            expected_repo = api("repos/" + repo)
            linked_repo = info.get("repository") or {}
            package_owner = info.get("owner") or {}

            print(
                "Package verification:",
                json.dumps(
                    {
                        "package": package,
                        "visibility": info.get("visibility"),
                        "owner": package_owner.get("login"),
                        "owner_id": package_owner.get("id"),
                        "linked_repository": linked_repo.get("full_name"),
                        "linked_repository_id": linked_repo.get("id"),
                        "expected_repository_id": expected_repo["id"],
                    },
                    sort_keys=True,
                ),
                flush=True,
            )

            if info.get("visibility") != "private":
                raise ValueError(f"{package}: private visibility required")

            if package_owner.get("id") != expected_repo["owner"]["id"]:
                raise ValueError(f"{package}: package owner mismatch or missing")

            # Repository-scoped Actions tokens may omit the linked
            # repository from otherwise valid private package metadata.
            # Never accept an explicitly conflicting association.
            linked_id = linked_repo.get("id")

            if linked_repo:
                if linked_id != expected_repo["id"]:
                    raise ValueError(
                        f"{package}: repository association mismatch"
                    )
            else:
                import os

                expected_package = (
                    repo.split("/", 1)[1] + "-" + service
                )

                trusted_context = (
                    os.environ.get("GITHUB_ACTIONS") == "true"
                    and os.environ.get("GITHUB_REPOSITORY") == repo
                    and os.environ.get("GITHUB_REPOSITORY_ID")
                    == str(expected_repo["id"])
                    and os.environ.get("GITHUB_REF") == "refs/heads/main"
                    and os.environ.get("GITHUB_SHA") == sha
                    and os.environ.get("GITHUB_EVENT_NAME")
                    == "workflow_dispatch"
                    and expected_repo.get("private") is True
                    and info.get("name") == expected_package
                    and package == expected_package
                )

                if not trusted_context:
                    raise ValueError(
                        f"{package}: missing association outside "
                        "trusted private release context"
                    )

                print(
                    f"{package}: linked repository metadata omitted "
                    "by workflow token; verified private package owner, "
                    "package name and repository execution context. "
                    "Registry authorization and digest checks remain required.",
                    flush=True,
                )
        layout = root / service
        index, platform = inspect(layout, sha, version)
        tags = run(ctl, "tag", "ls", remote).splitlines() if info else []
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
            if api(path)["visibility"] != "private":
                raise ValueError("Private visibility required")
        manifest["images"][service] = {
            "repository": remote,
            "digest": index,
            "linux_amd64": platform,
        }
        print(service, remote + "@" + index, "private")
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


if __name__ == "__main__":
    version = os.environ["VERSION"]
    if not re.fullmatch(
        r"v0\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(?:alpha|beta|rc)\.[1-9]\d*)?", version
    ):
        raise ValueError("Only pre-1.0 semantic versions allowed")
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = os.environ["GITHUB_SHA"]
    root = Path(os.environ["RUNNER_TEMP"])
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
