import json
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

    def test_fail_closed(self):
        for responses in [
            [{"private": False}],
            [{"private": True}, {"sha": "another"}],
            [{"private": True}, {"sha": "head"}, {"workflow_runs": []}],
        ]:
            with (
                patch.object(release, "api", side_effect=responses),
                self.assertRaises(ValueError),
            ):
                release.validate("fixture", "head")
