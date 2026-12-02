"""GitHub Actions layer: who can run code in which job, and which AWS role each job
can assume through OIDC."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field

from foothold.config import Config, RepoConfig
from foothold.iam.trust import trust_allows
from foothold.model import Evidence, Graph, Verdict
from foothold.scouts.aws import AwsLayer
from foothold.sourcemap import SourceDoc, load, pointer

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
FIRST_PARTY_OWNERS = {"actions", "github"}
OIDC_ACTION = "aws-actions/configure-aws-credentials"
GITHUB_OIDC_HOST = "token.actions.githubusercontent.com"
UNTRUSTED_TRIGGERS = {"pull_request_target", "workflow_run", "issue_comment", "issues"}
# Expressions whose value an outside contributor controls.
INJECTABLE = re.compile(
    r"\$\{\{\s*github\.(head_ref|event\.(issue|pull_request|comment|review|review_comment|"
    r"discussion|head_commit|commits|pages)[^}]*?(title|body|message|name|label|ref|email|"
    r"head_ref)\b)[^}]*\}\}"
)
HEAD_CHECKOUT = re.compile(r"github\.(head_ref|event\.pull_request\.head\.(sha|ref))")

ANYONE = "github:anyone"


@dataclass
class JobInfo:
    key: str
    repo: RepoConfig
    workflow_path: str
    job_id: str
    triggers: dict
    environment: str | None
    id_token: bool
    untrusted_reasons: list[tuple[str, str]] = field(default_factory=list)  # (reason, pointer)
    roles: list[tuple[str, str]] = field(default_factory=list)  # (role arn, pointer)
    unpinned: list[tuple[str, str]] = field(default_factory=list)  # (uses, pointer)


def _triggers(raw) -> dict:
    if isinstance(raw, str):
        return {raw: {}}
    if isinstance(raw, list):
        return {str(t): {} for t in raw}
    if isinstance(raw, dict):
        return {str(k): (v or {}) for k, v in raw.items()}
    return {}


def _id_token(perms) -> bool:
    if perms == "write-all":
        return True
    return isinstance(perms, dict) and perms.get("id-token") == "write"


def oidc_subjects(job: JobInfo) -> list[str]:
    """Possible values of the OIDC `sub` claim for this job.

    GitHub sets `repo:<repo>:environment:<env>` when the job uses an environment,
    `repo:<repo>:pull_request` for pull request events, and
    `repo:<repo>:ref:<ref>` otherwise.
    """
    repo = job.repo.full_name
    if job.environment:
        return [f"repo:{repo}:environment:{job.environment}"]
    subs: list[str] = []
    for trig, spec in job.triggers.items():
        if trig in ("pull_request", "pull_request_target"):
            subs.append(f"repo:{repo}:pull_request")
            if trig == "pull_request_target":
                subs.append(f"repo:{repo}:ref:refs/heads/{job.repo.default_branch}")
        elif trig == "push":
            branches = (spec or {}).get("branches") or ["*"]
            subs.extend(f"repo:{repo}:ref:refs/heads/{b}" for b in branches)
        else:
            subs.append(f"repo:{repo}:ref:refs/heads/{job.repo.default_branch}")
    return sorted(set(subs))


def globs_overlap(a: str, b: str) -> bool:
    return a == b or "*" in (a, b) or fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a)


def _parse_workflow(repo: RepoConfig, doc: SourceDoc, wf_rel: str) -> list[JobInfo]:
    data = doc.data or {}
    triggers = _triggers(data.get("on"))
    wf_perms = data.get("permissions")
    jobs = []
    for job_id, job in (data.get("jobs") or {}).items():
        job = job or {}
        jptr = pointer("jobs", job_id)
        env = job.get("environment")
        if isinstance(env, dict):
            env = env.get("name")
        perms = job.get("permissions", wf_perms)
        info = JobInfo(
            key=f"{repo.full_name}:{wf_rel}#{job_id}",
            repo=repo,
            workflow_path=wf_rel,
            job_id=job_id,
            triggers=triggers,
            environment=str(env) if env else None,
            id_token=_id_token(perms),
        )
        untrusted_trigger = bool(set(triggers) & UNTRUSTED_TRIGGERS)
        for i, step in enumerate(job.get("steps") or []):
            sptr = f"{jptr}/steps/{i}"
            uses = str(step.get("uses") or "")
            with_ = step.get("with") or {}
            if uses and not uses.startswith(("./", "docker://")) and "@" in uses:
                name, ref = uses.split("@", 1)
                owner = name.split("/", 1)[0]
                third_party = (
                    owner not in FIRST_PARTY_OWNERS and owner != repo.full_name.split("/")[0]
                )
                if third_party and not SHA_RE.match(ref):
                    info.unpinned.append((uses, sptr + "/uses"))
                if name == "actions/checkout" and untrusted_trigger:
                    ref_val = str(with_.get("ref") or "")
                    if HEAD_CHECKOUT.search(ref_val):
                        info.untrusted_reasons.append(
                            (f"{'/'.join(triggers)} checks out the pull request head", sptr)
                        )
                if name == OIDC_ACTION and with_.get("role-to-assume"):
                    info.roles.append((str(with_["role-to-assume"]), sptr + "/with/role-to-assume"))
            run = str(step.get("run") or "")
            # Under plain `pull_request`, fork code already runs with a read-only token
            # and no OIDC token, so an injected expression adds nothing for an outsider.
            if untrusted_trigger:
                m = INJECTABLE.search(run)
                if m:
                    info.untrusted_reasons.append(
                        (f"untrusted `{m.group(0)}` expanded inside run:", sptr + "/run")
                    )
        jobs.append(info)
    return jobs


@dataclass
class GithubLayer:
    jobs: list[JobInfo] = field(default_factory=list)
    docs: dict[str, SourceDoc] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def load_jobs(cfg: Config) -> GithubLayer:
    layer = GithubLayer()
    for repo in cfg.repos:
        wf_dir = cfg.root / repo.path / ".github" / "workflows"
        if not wf_dir.is_dir():
            layer.notes.append(f"{repo.full_name}: no workflows found at {repo.path}")
            continue
        for path in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
            doc = load(path, cfg.root)
            wf_rel = path.relative_to(cfg.root / repo.path).as_posix()
            layer.docs[f"{repo.full_name}:{wf_rel}"] = doc
            layer.jobs.extend(_parse_workflow(repo, doc, wf_rel))
    return layer


def _ev(doc: SourceDoc, ptr: str, text: str) -> Evidence:
    return Evidence(doc.path, ptr, text, doc.line(ptr))


def scout(cfg: Config, graph: Graph, aws: AwsLayer | None) -> GithubLayer:
    layer = load_jobs(cfg)
    provider = oidc_provider(cfg.aws_account)
    push_edges = [e for e in graph.edges_of("CAN_PUSH_TO")]

    for job in layer.jobs:
        wf_key = f"{job.repo.full_name}:{job.workflow_path}"
        doc = layer.docs[wf_key]
        repo_ref = graph.add_node("Repo", job.repo.full_name, full_name=job.repo.full_name)
        wf_ref = graph.add_node(
            "Workflow",
            wf_key,
            name=(doc.data or {}).get("name", job.workflow_path),
            path=doc.path,
            triggers=sorted(job.triggers),
        )
        graph.add_edge("HAS_WORKFLOW", repo_ref, wf_ref, evidence=[_ev(doc, "", wf_key)])
        job_ref = graph.add_node(
            "Job",
            job.key,
            name=job.job_id,
            workflow=wf_key,
            environment=job.environment or "",
            id_token=job.id_token,
            runs_untrusted_code=bool(job.untrusted_reasons),
        )
        graph.add_edge(
            "HAS_JOB", wf_ref, job_ref, evidence=[_ev(doc, pointer("jobs", job.job_id), job.key)]
        )

        # Outsiders: anyone on GitHub, for public repos with untrusted triggers.
        if job.untrusted_reasons and job.repo.visibility == "public":
            anyone = graph.add_node(
                "Identity", ANYONE, name="Any GitHub user", kind="external", foothold=True
            )
            graph.add_edge(
                "CAN_RUN_CODE_IN",
                anyone,
                job_ref,
                evidence=[_ev(doc, p, r) for r, p in job.untrusted_reasons],
                discriminator="untrusted-trigger",
                via="; ".join(r for r, _ in job.untrusted_reasons),
            )

        # Third-party action maintainers, through tags they can move.
        for uses, ptr in job.unpinned:
            name = uses.split("@", 1)[0]
            maint = graph.add_node(
                "Identity",
                f"maintainer:{name}",
                name=f"Maintainer of {name}",
                kind="third-party",
                foothold=True,
            )
            action = graph.add_node(
                "Action", uses, name=name, ref=uses.split("@", 1)[1], pinned=False
            )
            graph.add_edge("USES", job_ref, action, evidence=[_ev(doc, ptr, f"uses: {uses}")])
            graph.add_edge(
                "CAN_RUN_CODE_IN",
                maint,
                job_ref,
                evidence=[_ev(doc, ptr, f"uses: {uses} (tag, not a commit SHA)")],
                discriminator=f"unpinned:{uses}",
                via=f"unpinned third-party action {uses}",
            )

        # Insiders: credentials that can push a branch whose code this job runs.
        for edge in push_edges:
            if edge.dst[1] != job.repo.full_name:
                continue
            via = _push_runs_code(job, edge.props.get("branches") or ["*"])
            if via:
                graph.add_edge(
                    "CAN_RUN_CODE_IN",
                    edge.src,
                    job_ref,
                    evidence=[graph.evidence[k] for k in edge.evidence]
                    + [_ev(doc, "/on", f"{wf_key} triggers: {', '.join(job.triggers)}")],
                    discriminator="push",
                    via=via,
                )

        # OIDC: which AWS role can this job become?
        for role_arn, ptr in job.roles:
            step_ev = _ev(doc, ptr, f"role-to-assume: {role_arn}")
            role_ref = graph.add_node("Principal", role_arn, arn=role_arn, type="role")
            verdict, trust_ev, subs = oidc_verdict(job, role_arn, provider, aws)
            if not job.id_token:
                verdict = "unreachable"
            if verdict == "unreachable":
                continue
            graph.add_edge(
                "ASSUMES_VIA_OIDC",
                job_ref,
                role_ref,
                verdict=verdict,
                evidence=[step_ev, *trust_ev],
                subjects=subs,
            )
    return layer


def _push_runs_code(job: JobInfo, branches: list[str]) -> str | None:
    """Does pushing to one of these branches run the pusher's code in this job?

    Environment protection rules (required reviewers) are not read yet, so a job
    with an environment is treated like any other job.
    """
    for trig, spec in job.triggers.items():
        if trig == "pull_request":
            return "opens a pull request from a pushed branch"
        if trig == "pull_request_target" and job.untrusted_reasons:
            return "opens a pull request; the job checks out its head"
        if trig == "push":
            wanted = (spec or {}).get("branches") or ["*"]
            if any(globs_overlap(a, b) for a in branches for b in wanted):
                return f"pushes to a branch matching {wanted}"
    return None


def oidc_provider(account_id: str) -> str:
    return f"arn:aws:iam::{account_id}:oidc-provider/{GITHUB_OIDC_HOST}"


def oidc_verdict(
    job: JobInfo, role_arn: str, provider: str, aws: AwsLayer | None
) -> tuple[Verdict, list[Evidence], list[str]]:
    subs = oidc_subjects(job)
    if aws is None or role_arn not in aws.account.principals:
        return "unknown", [], subs
    role = aws.account.principals[role_arn]
    verdicts: list[Verdict] = []
    evidence: list[Evidence] = []
    for sub in subs:
        claims = {
            **aws.analyzer.time_context,
            f"{GITHUB_OIDC_HOST}:sub": sub,
            f"{GITHUB_OIDC_HOST}:aud": "sts.amazonaws.com",
        }
        td = trust_allows(
            role,
            kind="Federated",
            value=provider,
            account_id=aws.account.account_id,
            context=claims,
        )
        verdicts.append(td.verdict)
        evidence.extend(e for e in td.decision.evidence() if e not in evidence)
    if all(v == "reachable" for v in verdicts):
        return "reachable", evidence, subs
    if all(v == "unreachable" for v in verdicts):
        return "unreachable", evidence, subs
    # Some possible subjects match and some do not: the outcome depends on which
    # subject GitHub issues for this event, so it stays unknown.
    return "unknown", evidence, subs
