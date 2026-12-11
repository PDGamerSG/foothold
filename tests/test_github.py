import pytest

from foothold.config import RepoConfig, load_config
from foothold.model import Graph
from foothold.scouts import aws, github, identities, intent
from foothold.scouts.github import JobInfo, globs_overlap, oidc_subjects
from foothold.sourcemap import load_text


def job(triggers, env=None):
    repo = RepoConfig("acme/web", "repos/acme-web", "public", "main")
    return JobInfo("k", repo, "wf.yml", "build", triggers, env, True)


def test_oidc_subjects():
    assert oidc_subjects(job({"push": {"branches": ["main"]}})) == [
        "repo:acme/web:ref:refs/heads/main"
    ]
    assert oidc_subjects(job({"pull_request": {}})) == ["repo:acme/web:pull_request"]
    assert oidc_subjects(job({"push": {}}, env="production")) == [
        "repo:acme/web:environment:production"
    ]
    assert oidc_subjects(job({"pull_request_target": {}})) == [
        "repo:acme/web:pull_request",
        "repo:acme/web:ref:refs/heads/main",
    ]


def test_globs_overlap():
    assert globs_overlap("feature/*", "feature/x")
    assert globs_overlap("*", "main")
    assert not globs_overlap("feature/*", "main")


def test_parse_detects_unpinned_injection_and_head_checkout():
    text = """
on: pull_request_target
permissions: {id-token: write}
jobs:
  b:
    steps:
      - uses: actions/checkout@v4.1.1
        with: {ref: "${{ github.event.pull_request.head.sha }}"}
      - uses: someone/tool@v1
      - uses: someone/pinned@0123456789abcdef0123456789abcdef01234567
      - run: echo "${{ github.event.pull_request.title }}"
"""
    repo = RepoConfig("acme/web", "r", "public", "main")
    [info] = github._parse_workflow(repo, load_text(text, "wf.yml"), "wf.yml")
    assert info.id_token
    assert [u for u, _ in info.unpinned] == ["someone/tool@v1"]
    reasons = [r for r, _ in info.untrusted_reasons]
    assert any("checks out the pull request head" in r for r in reasons)
    assert any("pull_request.title" in r for r in reasons)


def test_injection_under_plain_pull_request_is_not_an_outsider_path():
    # Fork pull requests under `pull_request` get a read-only token and no OIDC token,
    # so an injected expression gives an outsider nothing new.
    text = """
on: pull_request
permissions: {id-token: write}
jobs:
  b:
    steps:
      - run: echo "${{ github.event.pull_request.title }}"
"""
    repo = RepoConfig("acme/web", "r", "public", "main")
    [info] = github._parse_workflow(repo, load_text(text, "wf.yml"), "wf.yml")
    assert info.untrusted_reasons == []


def test_acme_edges(acme):
    cfg = load_config(acme)
    g = Graph()
    intent.scout(cfg, g)
    identities.scout(cfg, g)
    layer = aws.scout(cfg, g)
    github.scout(cfg, g, layer)
    runs = {(e.src[1], e.dst[1]) for e in g.edges_of("CAN_RUN_CODE_IN")}
    assert ("github:anyone", "acme/web:.github/workflows/preview.yml#build") in runs
    assert (
        "maintainer:third-party-example/changed-files",
        "acme/api:.github/workflows/deploy.yml#deploy",
    ) in runs
    # Priya can push feature branches of acme/api, but deploy only runs from main.
    assert ("priya-github", "acme/api:.github/workflows/deploy.yml#deploy") not in runs
    oidc = {(e.src[1], e.dst[1]): e.verdict for e in g.edges_of("ASSUMES_VIA_OIDC")}
    assert oidc == {
        (
            "acme/api:.github/workflows/deploy.yml#deploy",
            "arn:aws:iam::111122223333:role/gha-deploy-api",
        ): "reachable",
        (
            "acme/web:.github/workflows/preview.yml#build",
            "arn:aws:iam::111122223333:role/gha-preview",
        ): "reachable",
        (
            "acme/web:.github/workflows/triage.yml#triage",
            "arn:aws:iam::111122223333:role/gha-triage",
        ): "reachable",
    }


# ---- GitHub's immutable OIDC subject (repositories created, renamed or transferred
# after 2026-07-15, or opted in): repo:OWNER@OWNER-ID/REPO@REPO-ID:...

IMMUTABLE = "owner_id: 123\nrepo_id: 456\noidc_subject: immutable\n"
OIDC_JOB = """
    on:
      push:
        branches: [main]
    permissions:
      id-token: write
    jobs:
      deploy:
        runs-on: ubuntu-latest
        steps:
          - uses: aws-actions/configure-aws-credentials@dc15517bef6b1d2dbba9c6871a971c61ecfbc08e
            with:
              role-to-assume: arn:aws:iam::111122223333:role/deploy
"""


def _oidc_build(tmp_path, pattern, repo_extra=""):
    import json

    from test_actions_rules import write_input

    from foothold.scan import build

    root = write_input(tmp_path, {"deploy.yml": OIDC_JOB}, repo_extra=repo_extra)
    authz = json.loads((root / "aws" / "authz.json").read_text())
    authz["RoleDetailList"].append(
        {
            "RoleName": "deploy",
            "Arn": "arn:aws:iam::111122223333:role/deploy",
            "AssumeRolePolicyDocument": {
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {
                            "Federated": "arn:aws:iam::111122223333:oidc-provider/"
                            "token.actions.githubusercontent.com"
                        },
                        "Action": "sts:AssumeRoleWithWebIdentity",
                        "Condition": {
                            "StringLike": {"token.actions.githubusercontent.com:sub": pattern}
                        },
                    }
                ]
            },
            "RolePolicyList": [],
            "AttachedManagedPolicies": [],
        }
    )
    (root / "aws" / "authz.json").write_text(json.dumps(authz, indent=2))
    return build(root)


def _oidc_verdicts(tmp_path, pattern, repo_extra=""):
    b = _oidc_build(tmp_path, pattern, repo_extra)
    # Jobs only: an outsider's own token (scouts/trust.py) is tested in test_trust.py.
    return [e.verdict for e in b.graph.edges_of("ASSUMES_VIA_OIDC") if e.src[0] == "Job"]


def _outsider_verdicts(b) -> dict[str, str]:
    return {
        e.src[1]: e.verdict for e in b.graph.edges_of("ASSUMES_VIA_OIDC") if e.src[0] == "Identity"
    }


def test_an_owner_prefix_wildcard_lets_a_look_alike_owner_in(tmp_path):
    # "repo:ex*" also matches an owner named "ex-anything", which anyone can register.
    assert _outsider_verdicts(_oidc_build(tmp_path / "a", "repo:ex*")) == {
        "github:anyone": "reachable"
    }
    # With the slash, only the organization's own repositories match.
    assert _outsider_verdicts(_oidc_build(tmp_path / "b", "repo:ex/*")) == {
        "github:org:ex": "unknown"
    }
    assert _outsider_verdicts(_oidc_build(tmp_path / "c", "repo:ex/site:*")) == {}


def test_immutable_repo_does_not_match_a_legacy_trust_pattern(tmp_path):
    assert _oidc_verdicts(tmp_path, "repo:ex/site:*", IMMUTABLE) == []


def test_immutable_repo_matches_a_trust_pattern_with_ids(tmp_path):
    assert _oidc_verdicts(tmp_path, "repo:ex@123/site@456:*", IMMUTABLE) == ["reachable"]


def test_legacy_repo_does_not_match_an_immutable_trust_pattern(tmp_path):
    assert _oidc_verdicts(tmp_path, "repo:ex@123/site@456:*") == []


def test_wildcard_pattern_matches_whichever_subject_the_repo_presents(tmp_path):
    assert _oidc_verdicts(tmp_path / "a", "repo:ex*", IMMUTABLE) == ["reachable"]
    assert _oidc_verdicts(tmp_path / "b", "repo:ex*") == ["reachable"]


def test_immutable_subjects_carry_both_ids_in_every_context():
    repo = RepoConfig(
        "acme/web", "r", "public", "main", owner_id="9", repo_id="7", oidc_subject="immutable"
    )
    j = JobInfo("k", repo, "wf.yml", "b", {"pull_request": {}, "push": {}}, None, True)
    assert oidc_subjects(j) == [
        "repo:acme@9/web@7:pull_request",
        "repo:acme@9/web@7:ref:refs/heads/*",
    ]
    j.environment = "prod"
    assert oidc_subjects(j) == ["repo:acme@9/web@7:environment:prod"]


def test_immutable_without_both_ids_is_a_config_error(tmp_path):
    import pytest
    from test_actions_rules import write_input

    from foothold.config import ConfigError

    root = write_input(tmp_path, {"deploy.yml": OIDC_JOB}, repo_extra="oidc_subject: immutable\n")
    with pytest.raises(ConfigError, match="owner_id"):
        load_config(root)


# ---- actions/checkout refuses fork code under pull_request_target and workflow_run
# (github.blog changelog 2026-06-18; backports v6.1.0 to v2.8.0 on 2026-07-20)

PRT = {"pull_request_target": {}}
V7 = "3d3c42e5aac5ba805825da76410c181273ba90b1"
V4_1_1 = "b4ffde65f46336ab88eb53be808477a3936bae11"


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("v7", "refused"),
        ("v4", "refused"),  # the floating tag now points at v4.4.0
        ("v4.4.0", "refused"),
        ("v4.3.1", "allowed"),
        ("v2.8.0", "refused"),
        ("v1", "allowed"),
        ("v8", "refused"),
        (V7, "refused"),
        (V4_1_1, "allowed"),
        ("0123456789abcdef0123456789abcdef01234567", "unknown"),
        ("main", "unknown"),
    ],
)
def test_checkout_guard_by_release(ref, expected):
    assert github.checkout_guard(f"actions/checkout@{ref}", {}, PRT) == expected


def test_checkout_guard_opt_out_and_unguarded_triggers():
    uses = f"actions/checkout@{V7}"
    assert github.checkout_guard(uses, {"allow-unsafe-pr-checkout": True}, PRT) == "allowed"
    assert github.checkout_guard(uses, {"allow-unsafe-pr-checkout": "true"}, PRT) == "allowed"
    # The guard covers pull_request_target and workflow_run only.
    assert github.checkout_guard(uses, {}, {"issue_comment": {}}) == "allowed"
    assert github.checkout_guard(uses, {}, {"workflow_run": {}}) == "refused"


def _reasons(uses: str, extra: str = "") -> tuple[list[str], list[str]]:
    text = f"""
on: pull_request_target
permissions: {{id-token: write}}
jobs:
  b:
    steps:
      - uses: {uses}
        with:
          ref: "${{{{ github.event.pull_request.head.sha }}}}"{extra}
"""
    repo = RepoConfig("acme/web", "r", "public", "main")
    [info] = github._parse_workflow(repo, load_text(text, "wf.yml"), "wf.yml")
    return [r for r, _ in info.untrusted_reasons], [r for r, _ in info.maybe_untrusted]


def test_a_guarded_checkout_of_the_head_is_not_an_outsider_route():
    sure, maybe = _reasons(f"actions/checkout@{V7}")
    assert sure == [] and maybe == []
    sure, _ = _reasons(f"actions/checkout@{V7}", "\n          allow-unsafe-pr-checkout: true")
    assert sure == ["pull_request_target checks out the pull request head"]
    sure, _ = _reasons(f"actions/checkout@{V4_1_1}")
    assert sure == ["pull_request_target checks out the pull request head"]
    sure, maybe = _reasons("actions/checkout@0123456789abcdef0123456789abcdef01234567")
    assert sure == [] and "cannot date" in maybe[0]
