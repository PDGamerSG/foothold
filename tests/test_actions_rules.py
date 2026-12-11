"""GitHub Actions rules beyond the Acme fixture: self-hosted runners, reusable
workflows and artifacts handed over by workflow_run."""

import json
import textwrap

from foothold.paths import load_findings
from foothold.scan import build, run_scan
from foothold.store import open_store

ACCT = "111122223333"
BUCKET = "arn:aws:s3:::site-data"
KEYS_USER = f"arn:aws:iam::{ACCT}:user/runner-keys"


def write_input(
    root, workflows, *, visibility="public", runner=None, extra_identities="", repo_extra=""
):
    (root / "aws").mkdir(parents=True)
    wf_dir = root / "repos" / "site" / ".github" / "workflows"
    wf_dir.mkdir(parents=True)
    for name, text in workflows.items():
        (wf_dir / name).write_text(textwrap.dedent(text).lstrip())
    (root / "foothold.yml").write_text(
        textwrap.dedent(
            f"""
            org: ex
            aws_account: "{ACCT}"
            repos:
              - full_name: ex/site
                path: repos/site
                visibility: {visibility}
            {{repo_extra}}
            crown_jewels:
              - arn: {BUCKET}
                reason: data
                actions: ["s3:GetObject"]
            """
        )
        .lstrip()
        .replace("{repo_extra}", textwrap.indent(repo_extra, "    ").strip("\n") or "")
    )
    runner_block = ""
    if runner is not None:
        runner_block = "    runner:\n" + textwrap.indent(runner, "      ")
    (root / "identities.yml").write_text(
        textwrap.dedent(
            """
            identities:
              - id: build-box
                kind: machine
                name: Build box
                credentials:
                  - id: box-keys
                    kind: aws-access-key
                    authenticates_as: {user}
            """
        )
        .lstrip()
        .format(user=KEYS_USER)
        + runner_block
        + extra_identities
    )
    read = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": BUCKET + "/*"}],
    }
    authz = {
        "UserDetailList": [
            {
                "UserName": "runner-keys",
                "Arn": KEYS_USER,
                "GroupList": [],
                "UserPolicyList": [{"PolicyName": "read", "PolicyDocument": read}],
                "AttachedManagedPolicies": [],
            }
        ],
        "RoleDetailList": [],
        "GroupDetailList": [],
        "Policies": [],
    }
    (root / "aws" / "authz.json").write_text(json.dumps(authz, indent=2))
    return root


PR_ON_RUNNER = {
    "ci.yml": """
        on: pull_request
        jobs:
          test:
            runs-on: [self-hosted, linux]
            steps:
              - run: make test
        """
}


def findings(root, tmp_path):
    """Findings, leaving out the ones that start at the runner machine itself."""
    run_scan(root, tmp_path / "s.rl")
    with open_store(tmp_path / "s.rl", readonly=True) as db:
        found = load_findings(db)
    return [f for f in found if f.foothold["key"] != "build-box"]


def test_fork_pull_request_reaches_what_the_runner_holds(tmp_path):
    root = write_input(tmp_path / "in", PR_ON_RUNNER, runner="labels: [linux]\n")
    [f] = findings(root, tmp_path)
    assert f.foothold["key"] == "github:anyone" and f.jewel["key"] == BUCKET
    assert [h.type for h in f.hops] == ["CAN_RUN_CODE_IN", "HOLDS", "AUTHENTICATES_AS", "ALLOWED"]
    assert "fork pull request to public ex/site" in f.hops[0].detail


def test_runner_needs_every_label_and_a_public_repo(tmp_path):
    root = write_input(tmp_path / "a", PR_ON_RUNNER, runner="labels: [windows]\n")
    b = build(root)
    assert not [e for e in b.graph.edges.values() if e.type == "RUNS_ON"]
    assert any("no identity in identities.yml declares that runner" in n for n in b.notes)

    root = write_input(
        tmp_path / "b", PR_ON_RUNNER, visibility="private", runner="labels: [linux]\n"
    )
    b = build(root)
    assert [e.type for e in b.graph.edges.values() if e.dst == ("Identity", "build-box")] == [
        "RUNS_ON"
    ]
    assert findings(root, tmp_path) == []


def test_unpinned_action_on_a_runner_reaches_the_machine(tmp_path):
    wf = {
        "release.yml": """
            on:
              push:
                branches: [main]
            jobs:
              release:
                runs-on: self-hosted
                steps:
                  - uses: someone/release-tool@v2
            """
    }
    root = write_input(tmp_path / "in", wf, visibility="private", runner="labels: []\n")
    [f] = findings(root, tmp_path)
    assert f.foothold["key"] == "maintainer:someone/release-tool"
    assert [h.type for h in f.hops][:2] == ["CAN_RUN_CODE_IN", "RUNS_ON"]


def test_moving_the_job_to_a_hosted_runner_is_a_tested_fix(tmp_path):
    from foothold.fixes.verify import plan_fix

    root = write_input(tmp_path / "in", PR_ON_RUNNER, runner="labels: [linux]\n")
    [f] = findings(root, tmp_path)
    plan = plan_fix(root, f.id)
    hosted = next(r for r in plan.results if r.candidate.template == "hosted-runner")
    assert hosted.status == "accepted" and hosted.lines_changed == 2
    assert "+    runs-on: ubuntu-latest" in hosted.diff
    # Removing the machine's own access also closes the path from the machine itself,
    # so it ranks first.
    assert plan.best.candidate.template == "remove-action" and plan.best.also_closed


CALLER = """
    on: pull_request_target
    permissions:
      id-token: write
      contents: read
    jobs:
      call:
        uses: ./.github/workflows/build.yml
        with:
          ref: ${{ github.event.pull_request.head.sha }}
    """
CALLEE = """
    on:
      workflow_call:
        inputs:
          ref:
            type: string
    jobs:
      build:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4.1.1
            with:
              ref: ${{ inputs.ref }}
          - run: make
    """


def test_reusable_workflow_runs_on_the_callers_trigger(tmp_path):
    root = write_input(tmp_path / "in", {"pr.yml": CALLER, "build.yml": CALLEE})
    b = build(root)
    jobs = {j.key: j for j in b.github.jobs}
    called = "ex/site:.github/workflows/pr.yml#call>.github/workflows/build.yml#build"
    # The reusable workflow never runs on its own, so it is only listed under its caller.
    assert "ex/site:.github/workflows/build.yml#build" not in jobs
    job = jobs[called]
    assert job.triggers == {"pull_request_target": {}} and job.id_token
    assert job.called_by == "ex/site:.github/workflows/pr.yml#call"
    # The caller passes the pull request head as an input; the callee checks it out.
    [(reason, ptr)] = job.untrusted_reasons
    assert "checks out the pull request head" in reason
    assert ptr == "/jobs/build/steps/0"
    edges = [e for e in b.graph.edges.values() if e.type == "CAN_RUN_CODE_IN"]
    assert [(e.src[1], e.dst[1]) for e in edges] == [("github:anyone", called)]


def test_reusable_workflow_permissions_are_capped_by_the_caller(tmp_path):
    caller = CALLER.replace("id-token: write", "id-token: none")
    callee = CALLEE.replace("    jobs:", "    permissions:\n      id-token: write\n    jobs:")
    root = write_input(tmp_path / "in", {"pr.yml": caller, "build.yml": callee})
    [job] = [j for j in build(root).github.jobs if j.called_by]
    assert not job.id_token


def test_remote_reusable_workflow_on_a_tag_is_unpinned(tmp_path):
    wf = {
        "ci.yml": """
            on: push
            jobs:
              lint:
                uses: other-org/workflows/.github/workflows/lint.yml@v1
            """
    }
    root = write_input(tmp_path / "in", wf, visibility="private")
    [job] = build(root).github.jobs
    assert job.unpinned == [
        ("other-org/workflows/.github/workflows/lint.yml@v1", "/jobs/lint/uses")
    ]


PR_BUILD = """
    name: PR build
    on: pull_request
    jobs:
      build:
        runs-on: ubuntu-latest
        steps:
          - run: make > out.txt
          - uses: actions/upload-artifact@v4
            with:
              name: out
              path: out.txt
    """
COMMENT = """
    on:
      workflow_run:
        workflows: ["PR build"]
        types: [completed]
    permissions:
      pull-requests: write
    jobs:
      comment:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/download-artifact@v4
            with:
              name: out
              run-id: ${{ github.event.workflow_run.id }}
              github-token: ${{ github.token }}
          - run: echo "${{ github.event.workflow_run.head_branch }}" > branch.txt
    """


def test_workflow_run_after_a_pull_request_takes_fork_input(tmp_path):
    root = write_input(tmp_path / "in", {"build.yml": PR_BUILD, "comment.yml": COMMENT})
    b = build(root)
    job = next(j for j in b.github.jobs if j.job_id == "comment")
    # The branch name is the fork's to choose: reachable.
    assert [r for r, _ in job.untrusted_reasons] == [
        "workflow_run `${{ github.event.workflow_run.head_branch }}` from the triggering run "
        "expanded inside run:"
    ]
    # The artifact is the fork's too, but whether the job runs it is not checked: unknown.
    assert [r for r, _ in job.maybe_untrusted] == [
        "downloads artifacts from the triggering run, which a fork pull request controls"
    ]
    verdicts = {
        e.discriminator: e.verdict
        for e in b.graph.edges.values()
        if e.type == "CAN_RUN_CODE_IN" and e.dst == ("Job", job.key)
    }
    assert verdicts == {"untrusted-trigger": "reachable", "untrusted-artifact": "unknown"}


def test_workflow_run_after_trusted_runs_only_is_not_flagged(tmp_path):
    push_build = PR_BUILD.replace("on: pull_request", "on: push")
    root = write_input(tmp_path / "in", {"build.yml": push_build, "comment.yml": COMMENT})
    job = next(j for j in build(root).github.jobs if j.job_id == "comment")
    assert not job.untrusted_reasons and not job.maybe_untrusted


def test_workflow_run_from_an_unknown_workflow_is_unknown(tmp_path):
    root = write_input(tmp_path / "in", {"comment.yml": COMMENT})
    job = next(j for j in build(root).github.jobs if j.job_id == "comment")
    assert not job.untrusted_reasons
    assert len(job.maybe_untrusted) == 2
    assert all("not in this input" in r for r, _ in job.maybe_untrusted)


DEPLOY = """
    on:
      push:
        branches: ["*"]
    jobs:
      deploy:
        runs-on: ubuntu-latest
        environment: production
        steps:
          - run: ./deploy.sh
    """
PUSHER = """
  - id: dev
    kind: developer
    credentials:
      - id: dev-gh
        kind: github-token
        can_push:
          - repo: ex/site
            branches: ["feature/*"]
"""


def push_edges(root):
    b = build(root)
    return [
        e
        for e in b.graph.edges.values()
        if e.type == "CAN_RUN_CODE_IN"
        and e.discriminator == "push"
        and e.dst[1].endswith("#deploy")
    ]


def test_a_branch_policy_stops_pushes_from_other_branches(tmp_path):
    env = "environments:\n  production:\n    branches: [main]\n"
    root = write_input(
        tmp_path / "a", {"deploy.yml": DEPLOY}, extra_identities=PUSHER, repo_extra=env
    )
    assert push_edges(root) == []
    # Without the policy, a feature branch push runs in the deploy job.
    root = write_input(tmp_path / "b", {"deploy.yml": DEPLOY}, extra_identities=PUSHER)
    [edge] = push_edges(root)
    assert edge.verdict == "reachable"


def test_required_reviewers_make_the_hop_unknown(tmp_path):
    env = "environments:\n  production:\n    reviewers: [release-managers]\n"
    root = write_input(
        tmp_path / "in", {"deploy.yml": DEPLOY}, extra_identities=PUSHER, repo_extra=env
    )
    [edge] = push_edges(root)
    assert edge.verdict == "unknown"
    assert "waits for approval by release-managers" in edge.props["via"]
    assert any("foothold.yml" == build(root).graph.evidence[k].file for k in edge.evidence)


PR_TARGET_ENV = """
    on: pull_request_target
    jobs:
      preview:
        runs-on: ubuntu-latest
        environment: preview
        steps:
          - run: echo "${{ github.event.pull_request.title }}"
    """


def test_outsider_runs_on_the_base_branch_under_pull_request_target(tmp_path):
    for branches, expected in (("[main]", ["reachable"]), ("[release]", [])):
        env = f"environments:\n  preview:\n    branches: {branches}\n"
        root = write_input(
            tmp_path / branches.strip("[]"), {"pt.yml": PR_TARGET_ENV}, repo_extra=env
        )
        edges = [
            e
            for e in build(root).graph.edges.values()
            if e.type == "CAN_RUN_CODE_IN" and e.src[1] == "github:anyone"
        ]
        assert [e.verdict for e in edges] == expected, branches


# ---- pull_request_target since 2025-12-08 (GitHub changelog 2025-11-07)

PR_TARGET_NO_CHECKOUT = """
    on: pull_request_target
    permissions:
      id-token: write
    jobs:
      label:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
          - run: ./label.sh
    """


def test_pull_request_target_runs_the_default_branch_workflow(tmp_path):
    # The workflow file and checkout come from the default branch, so a pusher who
    # opens a pull request runs nothing of theirs in the job.
    root = write_input(tmp_path, {"label.yml": PR_TARGET_NO_CHECKOUT}, extra_identities=PUSHER)
    runs = [
        e
        for e in build(root).graph.edges.values()
        if e.type == "CAN_RUN_CODE_IN" and e.dst[1].endswith("#label")
    ]
    assert runs == []


def test_environment_branch_policy_sees_the_merge_ref_for_pull_request(tmp_path):
    # pull_request runs evaluate environment rules against refs/pull/N/merge, which a
    # branch policy for main never matches.
    pr_env = """
        on: pull_request
        jobs:
          deploy:
            runs-on: ubuntu-latest
            environment: production
            steps:
              - run: ./deploy.sh
        """
    env = "environments:\n  production:\n    branches: [main]\n"
    root = write_input(tmp_path, {"d.yml": pr_env}, extra_identities=PUSHER, repo_extra=env)
    assert push_edges(root) == []
