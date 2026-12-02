from foothold.config import load_config
from foothold.iam.rules import admin_key, catalog
from foothold.iam.trust import trust_allows
from foothold.scouts import aws

ACCT = "111122223333"


def arn(kind, name):
    return f"arn:aws:iam::{ACCT}:{kind}/{name}"


def run(acme):
    layer = aws.load(load_config(acme))
    return layer, layer.analyzer.run()


def edges(analysis):
    return {(e.source, e.technique.id, e.target): e.verdict for e in analysis.escalations}


def test_catalog_loaded():
    ids = {t.id for t in catalog()}
    assert len(ids) == 91 and {"iam-001", "lambda-001", "lambda-003", "ec2-001"} <= ids


def test_expected_escalations(acme):
    _, analysis = run(acme)
    got = edges(analysis)
    expected = {
        (arn("user", "ci-legacy"), "iam-001", admin_key(ACCT)),
        (arn("user", "priya"), "lambda-003", arn("role", "prod-api-exec")),
        (arn("user", "priya"), "ec2-001", arn("role", "ec2-app")),
        (arn("role", "gha-preview"), "lambda-001", arn("role", "lambda-admin-exec")),
        (arn("role", "gha-preview"), "lambda-001", arn("role", "prod-api-exec")),
        (arn("role", "gha-preview"), "lambda-001", arn("role", "lambda-preview-exec")),
        (arn("role", "gha-deploy-api"), "lambda-003", arn("role", "prod-api-exec")),
    }
    assert set(got) == expected
    assert all(v == "reachable" for v in got.values())


def test_explicit_deny_blocks_break_glass(acme):
    _, analysis = run(acme)
    targets = {e.target for e in analysis.escalations}
    assert arn("role", "ec2-admin-break-glass") not in targets


def test_admins_detected(acme):
    _, analysis = run(acme)
    assert set(analysis.admins) == {
        arn("role", "lambda-admin-exec"),
        arn("role", "ec2-admin-break-glass"),
    }


def test_oidc_trust(acme):
    layer, _ = run(acme)
    preview = layer.account.principals[arn("role", "gha-preview")]
    provider = f"arn:aws:iam::{ACCT}:oidc-provider/token.actions.githubusercontent.com"
    claims = {
        "token.actions.githubusercontent.com:sub": "repo:acme/web:pull_request",
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
    }
    td = trust_allows(preview, kind="Federated", value=provider, account_id=ACCT, context=claims)
    assert td.verdict == "reachable"
    deploy = layer.account.principals[arn("role", "gha-deploy-api")]
    td = trust_allows(deploy, kind="Federated", value=provider, account_id=ACCT, context=claims)
    assert td.verdict == "unreachable"
    claims["token.actions.githubusercontent.com:sub"] = "repo:acme/api:environment:production"
    td = trust_allows(deploy, kind="Federated", value=provider, account_id=ACCT, context=claims)
    assert td.verdict == "reachable"


def test_evidence_points_at_statement_lines(acme):
    _, analysis = run(acme)
    esc = next(e for e in analysis.escalations if e.technique.id == "iam-001")
    assert esc.evidence and all(ev.file == "aws/authz.json" and ev.line for ev in esc.evidence)
    assert any("RotateDeployPolicy" in ev.excerpt for ev in esc.evidence)
