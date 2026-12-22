import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.ci import release


class Release(unittest.TestCase):
    def test_subject_and_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = Path(tmp)
            blobs = layout / "blobs" / "sha256"
            blobs.mkdir(parents=True)

            def put(data):
                p = layout / "input"
                p.write_text(json.dumps(data))
                digest = release.digest(p)
                p.rename(blobs / digest[7:])
                return {"digest": digest}

            config = put(
                {
                    "config": {
                        "Labels": {
                            "org.opencontainers.image.revision": "rev",
                            "org.opencontainers.image.version": "version",
                        }
                    }
                }
            )
            image = dict(put({"config": config}), platform={"architecture": "amd64"})
            for subject in (image["digest"][7:], "invalid"):
                statement = put(
                    {
                        "predicateType": "https://slsa.dev/provenance/v1",
                        "subject": [{"digest": {"sha256": subject}}],
                    }
                )
                statement["mediaType"] = "application/vnd.in-toto+json"
                proof = put({"layers": [statement]})
                proof["annotations"] = {"vnd.docker.reference.digest": image["digest"]}
                index = put({"manifests": [image, proof]})
                (layout / "index.json").write_text(json.dumps({"manifests": [index]}))
                if subject == "invalid":
                    with self.assertRaises(ValueError):
                        release.inspect(layout, "rev", "version")
                else:
                    self.assertEqual(
                        release.inspect(layout, "rev", "version"),
                        (index["digest"], image["digest"]),
                    )
                    with self.assertRaises(ValueError):
                        release.inspect(layout, "different", "version")

    def setUp(self):
        self.repo = {
            "full_name": release.CANONICAL,
            "id": 12,
            "owner": {"id": 34},
            "private": False,
        }
        self.package = {
            "name": "homelab-ops-backend",
            "visibility": "private",
            "owner": {"id": 34, "login": "roguespyder"},
            "repository": {"id": 12, "full_name": release.CANONICAL},
        }
        env = patch.dict(
            os.environ,
            {
                "GITHUB_EVENT_NAME": "workflow_dispatch",
                "GITHUB_REF": "refs/heads/main",
                "GH_TOKEN": "fixture",
                "GITHUB_ACTOR": "fixture",
                "EVIDENCE_REPOSITORY": "roguespyder/evidence",
                "EVIDENCE_TOKEN": "fixture",
                "GITHUB_RUN_ID": "123",
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def test_public_canonical(self):
        green = {
            "workflow_runs": [
                {
                    "conclusion": "success",
                    "head_sha": "head",
                    "event": "push",
                    "head_branch": "main",
                }
            ]
        }
        with patch.object(
            release,
            "api",
            side_effect=[self.repo, {"sha": "head"}, green, green, green],
        ):
            self.assertEqual(release.validate(release.CANONICAL, "head"), self.repo)

    def test_fail_closed(self):
        with patch.object(release, "api") as api, self.assertRaises(ValueError):
            release.validate("wrong/repo", "head")
        api.assert_not_called()
        for responses in [
            [self.repo, {"sha": "another"}],
            [self.repo, {"sha": "head"}] + [{"workflow_runs": []}] * 60,
            [
                self.repo,
                {"sha": "head"},
                {"workflow_runs": [{"conclusion": "failure", "head_sha": "head"}]},
            ],
        ]:
            with (
                patch.object(release, "api", side_effect=responses),
                patch.object(release.time, "sleep"),
                self.assertRaises(ValueError),
            ):
                release.validate(release.CANONICAL, "head")

    def test_package_metadata(self):
        for overrides in (
            {},
            {"visibility": "public"},
            {"owner": {"id": 99}},
            {"repository": {"id": 99}},
            {"repository": None},
            {"name": None},
        ):
            info = {**self.package, **overrides} if overrides else {}
            with (
                patch.object(release, "api", return_value=info),
                self.assertRaises(ValueError),
            ):
                release.verify_package("path", "homelab-ops-backend", self.repo)
        with patch.object(release, "api", return_value=self.package):
            release.verify_package("path", "homelab-ops-backend", self.repo)

    def test_both_packages_before_registry_writes(self):
        with (
            patch.object(release, "validate", return_value=self.repo),
            patch.object(release, "evidence_destination"),
            patch.object(
                release,
                "digest",
                return_value="sha256:5d29de7d03b04b50e03d7504bf57430d0d0cb434ffa126989b09960f1b0180e4",
            ),
            patch.object(
                release, "verify_package", side_effect=[None, ValueError]
            ) as verify,
            patch.object(release, "run") as registry,
            patch.object(release.subprocess, "run") as login,
            self.assertRaises(ValueError),
        ):
            release.publish(Path("/unused"), release.CANONICAL, "head", "version")
        self.assertEqual(verify.call_count, 2)
        registry.assert_not_called()
        login.assert_not_called()

    def test_immutable_conflict(self):
        with (
            patch.object(release, "validate", return_value=self.repo),
            patch.object(release, "evidence_destination"),
            patch.object(
                release,
                "digest",
                return_value="sha256:5d29de7d03b04b50e03d7504bf57430d0d0cb434ffa126989b09960f1b0180e4",
            ),
            patch.object(release, "verify_package"),
            patch.object(release, "inspect", return_value=("index", "platform")),
            patch.object(release.subprocess, "run"),
            patch.object(
                release, "run", side_effect=["", "version", "other"]
            ) as registry,
            self.assertRaisesRegex(ValueError, "Immutable tag conflict"),
        ):
            release.publish(Path("/unused"), release.CANONICAL, "head", "version")
        self.assertFalse(any("copy" in call.args for call in registry.call_args_list))

    def test_evidence_fails_closed(self):
        with (
            patch.dict(os.environ, {"EVIDENCE_TOKEN": ""}),
            self.assertRaises(ValueError),
        ):
            release.evidence_destination()
        for info in (
            {},
            {"full_name": "roguespyder/evidence", "private": False},
            {
                "full_name": "roguespyder/evidence",
                "private": True,
                "visibility": "private",
            },
        ):
            with (
                patch.object(release, "api", return_value=info),
                self.assertRaises(ValueError),
            ):
                release.evidence_destination()
        with (
            patch.object(release, "validate", return_value=self.repo),
            patch.object(release, "evidence_destination", side_effect=ValueError),
            patch.object(release, "run") as registry,
            self.assertRaises(ValueError),
        ):
            release.publish(Path("/unused"), release.CANONICAL, "head", "version")
        registry.assert_not_called()

    def test_evidence_upload_failure_prevents_registry_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            for service in (*release.SERVICES, "dependencies"):
                for suffix in ("spdx.json", "grype.json"):
                    (reports / f"{service}.{suffix}").write_text("{}")
            with (
                patch.object(release, "validate", return_value=self.repo),
                patch.object(
                    release,
                    "evidence_destination",
                    return_value=("roguespyder/evidence", "fixture"),
                ),
                patch.object(
                    release,
                    "digest",
                    return_value="sha256:5d29de7d03b04b50e03d7504bf57430d0d0cb434ffa126989b09960f1b0180e4",
                ),
                patch.object(release, "verify_package"),
                patch.object(release, "inspect", return_value=("index", "platform")),
                patch.object(release, "run", return_value="") as registry,
                patch.object(
                    release.subprocess,
                    "run",
                    side_effect=[None, release.subprocess.CalledProcessError(1, "gh")],
                ) as commands,
                self.assertRaises(release.subprocess.CalledProcessError),
            ):
                release.publish(root, release.CANONICAL, "head", "version")
            self.assertFalse(
                any("copy" in call.args for call in registry.call_args_list)
            )
            self.assertIn("--draft", commands.call_args.args[0])
            self.assertIn("roguespyder/evidence", commands.call_args.args[0])
            with release.tarfile.open(root / "release-evidence.tar.gz") as archive:
                self.assertEqual(len(archive.getnames()), 9)
                self.assertIn("manifest.json", archive.getnames())
                self.assertIn("SHA256SUMS", archive.getnames())
