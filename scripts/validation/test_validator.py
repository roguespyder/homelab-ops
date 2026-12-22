"""Exercise the launcher's real Bash and Git paths without testing the app twice."""

import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUB = """#!/usr/bin/env bash
set -eu
[[ -z ${OPS_API_TOKEN:-} && -z ${OPENAI_API_KEY:-} ]] || exit 99
[[ ${OPS_INTELLIGENCE_ENABLED:-} == false && ${OPS_SCHEDULING_ENABLED:-} == false ]] || exit 99
[[ ${KUBECONFIG:-} == /dev/null && -z ${PYTHONOPTIMIZE:-} && -z ${PYTEST_ADDOPTS:-} ]] || exit 99
echo "${PWD##*/} ${0##*/} $*" >> "$HOME/calls"
mkdir -p "$TMPDIR/nested"
echo "fixture output" >&2
if [[ "${BLOCK:-}" == "$*" ]]; then
    echo "$$" > "$HOME/ready"
    exec sleep 30
fi
if [[ "${FAIL:-}" == "$*" ]]; then exit 42; fi
"""

BACKEND = [
    "backend python -m pip check",
    "backend python -m ruff check .",
    "backend python -m ruff format --check .",
    "backend python -m pytest -v -o faulthandler_timeout=15",
]
FRONTEND = [
    "checkout node --version",
    "checkout npm --version",
    "frontend npm run lint",
    "frontend npm run build",
    "frontend npm test",
]
HELM = ["checkout python scripts/ci/chart.py"]
APP = BACKEND + FRONTEND + ["frontend npm run acceptance"]
FULL_REGRESSIONS = [
    "checkout python -m unittest -v scripts.validation.test_validator",
    "checkout python -m unittest -v scripts.ci.test_release scripts.ci.test_ops_automation",
]


FULL = FULL_REGRESSIONS + ["checkout python -"] + APP + HELM


class Validator(unittest.TestCase):
    """Use a disposable checkout and invoke from outside it, as an operator can."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "checkout"
        self.launch = self.repo / "rs_validate_app.sh"
        self.logs = self.home / "logs/roguespyder-ops"
        self.calls = self.home / "calls"
        self.calls.touch()
        for name in ("scripts/validation", "backend/.venv/bin", "frontend", "bin"):
            (self.repo / name).mkdir(parents=True)
        for script in ("rs_validate_app.sh", "scripts/validation/validate.sh"):
            shutil.copy(ROOT / script, self.repo / script)
        # A small PATH keeps global Helm, ShellCheck and the operator's NVM out.
        tools = self.repo / "bin"
        for tool in [
            "bash",
            "cat",
            "chmod",
            "date",
            "dirname",
            "find",
            "git",
            "mkdir",
            "mktemp",
            "mv",
            "realpath",
            "sed",
            "sleep",
            "tee",
            "timeout",
        ]:
            (tools / tool).symlink_to(shutil.which(tool))
        for name in ("backend/.venv/bin/python", "bin/node", "bin/npm"):
            stub = self.repo / name
            stub.write_text(STUB)
            stub.chmod(0o700)
        self.env = {"HOME": str(self.home), "PATH": str(tools)}
        subprocess.run(["git", "init", "-q"], cwd=self.repo, env=self.env, check=True)
        subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "commit", "--allow-empty", "-qm", "Initial fixture"],
            cwd=self.repo, env=self.env, check=True,
        )

    def invoke(self, *args, code=0, **env):
        result = subprocess.run(
            [self.launch, *args],
            check=False,
            cwd=self.home,
            env=self.env | env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stdout)
        self.assertFalse(list(self.home.rglob(".work-*")))
        return result.stdout

    def test_usage(self):
        self.assertIn("--quick", self.invoke("--help"))
        for args in [("--bad",), ("--quick", "--helm"), ("",)]:
            self.assertIn("Usage", self.invoke(*args, code=2))
        self.assertFalse(self.logs.exists())
        self.assertIn(
            "outside",
            self.invoke("--helm", code=2, RS_VALIDATION_LOG_DIR="checkout/logs"),
        )

    def test_modes(self):
        """Exact command sequences also catch accidental repeat builds or test runs."""
        quick = BACKEND[:3] + FRONTEND[:3] + ["frontend npm run typecheck"]
        for args, expected in [
            ([], FULL),
            (["--full"], FULL),
            (["--quick"], quick),
            (["--backend"], BACKEND),
            (["--frontend"], FRONTEND),
            (["--helm"], HELM),
        ]:
            with self.subTest(args=args):
                self.calls.write_text("")
                output = self.invoke(
                    *args,
                    OPS_API_TOKEN="fixture",
                    OPENAI_API_KEY="fixture",
                    OPS_INTELLIGENCE_ENABLED="true",
                    PYTHONOPTIMIZE="1",
                    PYTEST_ADDOPTS="-k fixture",
                )
                self.assertEqual(self.calls.read_text().splitlines(), expected)
                self.assertIn("FAIL 0", output)
                if expected in (FULL, quick):
                    self.assertIn("SKIP | ShellCheck", output)
        self.assertEqual(len(list(self.logs.glob("*.log"))), 6)

    def test_full_regression_stages_use_repository_root_and_keep_failures(self):
        output = self.invoke(
            "--full",
            FAIL="-m unittest -v scripts.ci.test_release scripts.ci.test_ops_automation",
            code=42,
        )
        calls = self.calls.read_text().splitlines()
        for expected in FULL_REGRESSIONS:
            self.assertEqual(calls.count(expected), 1)
        self.assertEqual(calls[:2], FULL_REGRESSIONS)
        self.assertIn("FAIL | Release security regressions", output)
        self.assertIn("PASS | Repository validation regressions", output)

    def test_log_and_failure(self):
        output = self.invoke(
            "--full", FAIL="run build", code=42, RS_VALIDATION_LOG_DIR="my logs"
        )
        (log,) = (self.home / "my logs").iterdir()
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertEqual(log.read_text(), output)
        self.assertIn("fixture output", output)
        self.assertIn("SKIP | Playwright", output)
        self.assertNotIn("frontend npm run acceptance", self.calls.read_text())
        self.assertIn("PASS | Helm", output)
        self.assertIn("Finished:", output)

    def test_bootstrap_pipeline(self):
        """The setup script calls the shared pipeline directly with no mode argument."""
        subprocess.run(
            [self.repo / "scripts/validation/validate.sh"],
            cwd=self.home,
            env=self.env | {"TMPDIR": str(self.home), "OPS_API_TOKEN": "fixture"},
            capture_output=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(self.calls.read_text().splitlines(), APP)

    def test_shared_pipeline_rejects_ambiguous_modes(self):
        for args in [("",), ("--quick", "--full"), ("--unknown",)]:
            result = subprocess.run(
                [self.repo / "scripts/validation/validate.sh", *args],
                check=False,
                cwd=self.home,
                env=self.env,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 2)
        self.assertEqual(self.calls.read_text(), "")

    def test_first_failure_survives_later_failures(self):
        # An unstaged script isn't required to have an executable bit.
        (self.repo / "broken.sh").write_text("if true\n")
        output = self.invoke("--quick", FAIL="run lint", code=2)
        self.assertIn("FAIL | Bash syntax", output)
        self.assertIn("FAIL | ESLint", output)
        self.assertIn("PASS | TypeScript", output)

    def test_git_diagnostics(self):
        # A staged line and an unstaged edit should each fail without copying
        # either line into the log.
        path = self.repo / "settings"
        path.write_text("private staged value  \n")
        subprocess.run(
            ["git", "add", "settings"], cwd=self.repo, env=self.env, check=True
        )
        path.write_text("private unstaged value  \n")
        output = self.invoke("--quick", code=2)
        self.assertIn("FAIL | Unstaged whitespace", output)
        self.assertIn("FAIL | Staged whitespace", output)
        self.assertNotIn("private", output)

    def test_missing_required_tool(self):
        (self.repo / "backend/.venv/bin/python").unlink()
        output = self.invoke("--quick", code=127)
        self.assertIn("FAIL | Backend dependencies", output)
        self.assertIn("PASS | ESLint", output)

    def test_interrupt(self):
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sig=sig):
                self.interrupt(sig)

    def interrupt(self, sig):
        existing = set(self.logs.glob("*.log"))
        with subprocess.Popen(
            [self.launch, "--helm"],
            cwd=self.home,
            env=self.env | {"BLOCK": "scripts/ci/chart.py"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as proc:
            ready = self.home / "ready"
            try:
                for _ in range(200):
                    if ready.exists():
                        break
                    time.sleep(0.01)
                self.assertTrue(ready.exists())
                # Confirm output arrived before the blocking stage exited.
                (log,) = set(self.logs.glob("*.log")) - existing
                for _ in range(100):
                    if "fixture output" in log.read_text():
                        break
                    time.sleep(0.01)
                self.assertIn("fixture output", log.read_text())
                (work,) = self.logs.glob(".work-*")
                self.assertEqual(work.stat().st_mode & 0o777, 0o700)
                ready.unlink()
                proc.send_signal(sig)
                output, _ = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 128 + sig, output)
                self.assertIn(b"interrupted", output)
                self.assertIn(b"FAIL 1", output)
                self.assertFalse(list(self.logs.glob(".work-*")))
            finally:
                if proc.poll() is None:
                    proc.kill()
