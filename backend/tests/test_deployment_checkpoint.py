"""Guard the explicitly reviewed private evaluation deployment checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_private_evaluation_exception_remains_opt_in_and_namespace_scoped():
    script = (ROOT / "scripts/deploy/homelab.sh").read_text()
    assert "RS_ALLOW_UNENCRYPTED_SECRETS_EVAL" in script
    assert '== "ISSUE-126"' in script
    assert '[[ "$RS_NAMESPACE" == roguespyder-eval ]]' in script
    assert "K3s Secret encryption remains disabled" in script
    assert "not certified production-ready" in script


def test_deployment_integrity_acceptance_contract_is_retained():
    script = (ROOT / "scripts/deploy/homelab.sh").read_text()
    for contract in (
        'history "$RS_RELEASE" -o json',
        "--rollback-on-failure --wait --timeout 10m",
        "Additive schema migration",
        '"namespaceSelector"',
        '"podSelector"',
        'probe.get("status") != "reachable"',
        "Verifying sustained application health for 30 seconds",
        "Recovered startup/readiness warnings are non-blocking",
    ):
        assert contract in script
