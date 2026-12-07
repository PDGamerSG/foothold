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
      - uses: actions/checkout@v4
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
