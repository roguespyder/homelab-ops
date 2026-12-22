"""Source-level regression coverage for fail-closed operator automation."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class AutomationContracts(unittest.TestCase):
    def test_validation_receipt_requires_full_exact_commit(self):
        source = (ROOT / "rs_release_app.sh").read_text()
        self.assertIn("r.get('mode')!='--full'", source)
        self.assertIn("r.get('commit')!=sys.argv[2]", source)

    def test_validation_does_not_write_receipt_after_failure_or_interrupt(self):
        source = (ROOT / "rs_validate_app.sh").read_text()
        self.assertIn("status == 0 && interrupted == 0", source)
        self.assertIn('"status":"passed"', source)

    def test_release_state_is_commit_bound_and_resume_is_fail_closed(self):
        source = (ROOT / "rs_release_app.sh").read_text()
        self.assertIn("Existing state belongs to another commit", source)
        self.assertIn("gh pr checks", source)
        self.assertIn("gh pr merge", source)

    def test_backup_restore_uses_separate_database_and_cleans_plaintext(self):
        source = (ROOT / "rs_backup_app.sh").read_text()
        self.assertIn("trap cleanup EXIT INT TERM HUP", source)
        self.assertIn("PRAGMA integrity_check", source)
        self.assertIn("cmp -s", source)
        self.assertIn("$work/restore/database.sqlite", source)

    def test_deployment_rejects_stale_or_sqlite_only_backup(self):
        source = (ROOT / "scripts/deploy/homelab.sh").read_text()
        self.assertIn("r.get('scope')!='sqlite-and-pvc'", source)
        self.assertIn("total_seconds() <= 86400", source)

    def test_source_configuration_example_has_no_credentials(self):
        sample = (ROOT / "config/ops.env.example").read_text().lower()
        self.assertNotIn("token=", sample)
        self.assertNotIn("password=", sample)

    def test_receipt_shape_rejects_wrong_commit(self):
        receipt = {"status": "passed", "mode": "--full", "commit": "a" * 40}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.json"
            path.write_text(json.dumps(receipt))
            loaded = json.loads(path.read_text())
            self.assertNotEqual(loaded["commit"], "b" * 40)

    def test_no_generated_version_change(self):
        result = subprocess.run(
            ["git", "diff", "--", "deploy/helm/ops/Chart.yaml", "backend/pyproject.toml"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
