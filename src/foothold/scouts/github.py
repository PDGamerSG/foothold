"""GitHub Actions layer: who can run code in which job, and which AWS role each job
can assume through OIDC."""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from functools import cache
from importlib import resources

from foothold.config import Config, RepoConfig
from foothold.iam.trust import trust_allows
from foothold.model import Evidence, Graph, Verdict, combine_verdicts
from foothold.scouts import identities
from foothold.scouts.aws import AwsLayer
from foothold.sourcemap import SourceDoc, load, pointer

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
FIRST_PARTY_OWNERS = {"actions", "github"}
OIDC_ACTION = "aws-actions/configure-aws-credentials"
GITHUB_OIDC_HOST = "token.actions.githubusercontent.com"
UNTRUSTED_TRIGGERS = {
    "pull_request_target",
    "workflow_run",
    "issue_comment",
    "issues",
    "discussion",
    "discussion_comment",
}
# Expressions whose value an outside contributor controls.
INJECTABLE = re.compile(
    r"\$\{\{\s*github\.(head_ref|event\.(issue|pull_request|comment|review|review_comment|"
    r"discussion|head_commit|commits|pages)[^}]*?(title|body|message|name|label|ref|email|"
    r"head_ref)\b)[^}]*\}\}"
)
HEAD_CHECKOUT = re.compile(
    r"github\.(head_ref|event\.pull_request\.(head\.(sha|ref)|merge_commit_sha))"
    r"|refs/pull/"
)
# A fork's repository as the checkout source.
FORK_REPO = re.compile(r"github\.event\.pull_request\.head\.repo\.full_name")
# A run: step that fetches pull request code itself.
RUN_FETCH = re.compile(
    r"\bgh\s+pr\s+checkout\b|\bgit\s+(fetch|pull)\b[^\n]*\b(pull/|refs/pull/)"
    r"|\bgit\s+(checkout|switch)\b[^\n]*\$\{\{\s*github\.(head_ref|event\.pull_request\.head)"
)
SCRIPT_ACTION = "actions/github-script"
# workflow_run: what the triggering run hands over. A fork controls these when the
# triggering workflow runs on pull_request.
WR_HEAD = re.compile(r"github\.event\.workflow_run\.head_(sha|branch)")
WR_INJECT = re.compile(
    r"\$\{\{\s*github\.event\.workflow_run\.(head_branch|display_title|"
    r"head_commit\.(message|author\.(name|email)))[^}]*\}\}"
)
ARTIFACT_ACTIONS = {"actions/download-artifact", "dawidd6/action-download-artifact"}
CHECKOUT = "actions/checkout"
# Triggers under which actions/checkout (since 2026-06-18, backported 2026-07-20) refuses
# fork pull request code unless allow-unsafe-pr-checkout is true.
CHECKOUT_GUARDED = {"pull_request_target", "workflow_run"}
VERSION_REF = re.compile(r"^v(\d+)(?:\.(\d+))?(?:\.(\d+))?$")

ANYONE = "github:anyone"

# AG-002: coding agents that run as a workflow step. By default each one runs only for
# users with write access; these inputs (from each action's documentation) remove that
# gate. run-gemini-cli has no such gate at all, so any trigger can start it.
AGENT_ACTIONS: dict[str, dict[str, str]] = {
    "anthropics/claude-code-action": {
        "allowed_non_write_users": "*",
        "allowed_bots": "*",
        "allow_fork_prs": "true",
    },
    "openai/codex-action": {"allow-users": "*"},
    "google-github-actions/run-gemini-cli": {},
}
# Triggers that a user without write access can fire on a public repository.
OUTSIDER_TRIGGERS = {
    "issues",
    "issue_comment",
    "pull_request_target",
    "pull_request_review_comment",
}
INSTRUCT_DETAIL = "reachable if the agent follows injected text"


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
    pinned: list[tuple[str, str]] = field(default_factory=list)  # third party by SHA
    runs_on: list[str] = field(default_factory=list)  # runner labels, lower case
    # A job-level `uses:` of a reusable workflow in the same repo: (path, pointer, with).
    calls: tuple[str, str, dict] | None = None
    called_by: str | None = None  # key of the caller job, for jobs of a reusable workflow
    # workflow_run hand-overs, settled once the triggering workflows are known:
    # (kind, reason, pointer), kind is checkout, inject or artifact.
    run_inputs: list[tuple[str, str, str]] = field(default_factory=list)
    maybe_untrusted: list[tuple[str, str]] = field(default_factory=list)  # (reason, pointer)
    # CI agents an outsider can start: (action, gate input or "", pointer)
    agents: list[tuple[str, str, str]] = field(default_factory=list)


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


def _labels(raw) -> list[str]:
    """Runner labels from runs-on: a label, a list of labels, or {group, labels}."""
    if isinstance(raw, dict):
        out = _labels(raw.get("labels"))
        if raw.get("group"):
            out.append(f"group:{str(raw['group']).lower()}")
        return out
    if isinstance(raw, str):
        return [raw.lower()]
    if isinstance(raw, list):
        return [str(x).lower() for x in raw]
    return []


def self_hosted(job: JobInfo) -> bool:
    return "self-hosted" in job.runs_on


@dataclass
class Runner:
    identity: str  # identities.yml id of the machine
    labels: set[str]
    repos: list[str] | None  # None: any repo in foothold.yml
    pointer: str

    def takes(self, job: JobInfo) -> bool:
        if self.repos is not None and job.repo.full_name not in self.repos:
            return False
        return set(job.runs_on) <= self.labels


def load_runners(cfg: Config) -> tuple[list[Runner], SourceDoc | None]:
    doc = identities.load(cfg.root)
    if doc is None:
        return [], None
    out = []
    for i, ident in enumerate((doc.data or {}).get("identities") or []):
        runner = ident.get("runner")
        if not runner or "id" not in ident:
            continue
        labels = {str(x).lower() for x in runner.get("labels") or []} | {"self-hosted"}
        if runner.get("group"):
            labels.add(f"group:{str(runner['group']).lower()}")
        repos = runner.get("repos")
        out.append(
            Runner(
                ident["id"],
                labels,
                list(repos) if repos else None,
                pointer("identities", i, "runner"),
            )
        )
    return out, doc


def oidc_subjects(job: JobInfo) -> list[str]:
    """Possible values of the OIDC `sub` claim for this job.

    GitHub sets `repo:<repo>:environment:<env>` when the job uses an environment,
    `repo:<repo>:pull_request` for pull request events, and
    `repo:<repo>:ref:<ref>` otherwise. For a repository on the immutable subject format,
    <repo> is `OWNER@OWNER_ID/REPO@REPO_ID` in every one of these.
    """
    repo = job.repo.oidc_repo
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


INPUT_REF = re.compile(r"\$\{\{\s*inputs\.([A-Za-z0-9_-]+)\s*\}\}")


def _expand(text: str, inputs: dict) -> str:
    """Replace ${{ inputs.x }} with what the caller passes, so the checks see it."""
    if not inputs:
        return text
    return INPUT_REF.sub(lambda m: str(inputs.get(m.group(1), m.group(0))), text)


@cache
def _checkout_releases() -> dict:
    text = resources.files("foothold.data").joinpath("checkout_releases.json").read_text()
    return json.loads(text)


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.lstrip("v").split("."))


def checkout_guard(uses: str, with_: dict, triggers: dict) -> str:
    """Does actions/checkout itself refuse fork pull request code in this step?

    "refused": the release refuses it (v7, or a backport: v6.1.0, v5.1.0, v4.4.0, v3.7.0,
    v2.8.0 and later in each line, and every floating major tag from v2, which now points
    at one of those). "allowed": an older release, `allow-unsafe-pr-checkout: true`, or a
    trigger the guard does not cover (issues, issue_comment). "unknown": a commit or branch
    Foothold cannot date.
    """
    if str(with_.get("allow-unsafe-pr-checkout", "")).strip().lower() == "true":
        return "allowed"
    if not set(triggers) <= CHECKOUT_GUARDED:
        return "allowed"
    ref = uses.split("@", 1)[1] if "@" in uses else ""
    table = _checkout_releases()
    floor = {int(k): _version(v) for k, v in table["protected_from"].items()}
    m = VERSION_REF.match(ref)
    if m:
        major = int(m.group(1))
        if major > max(floor):
            return "refused"
        if major not in floor:
            return "allowed"  # v1 never got the guard
        if m.group(2) is None:
            return "refused"  # a floating major tag now points at the guarded release
        version = (major, int(m.group(2)), int(m.group(3) or 0))
        return "refused" if version >= floor[major] else "allowed"
    tag = table["releases"].get(ref.lower())
    if tag:
        version = _version(tag)
        return "refused" if version >= floor.get(version[0], (99,)) else "allowed"
    return "unknown"


def _third_party(uses: str, repo: RepoConfig) -> bool:
    owner = uses.split("@", 1)[0].split("/", 1)[0]
    return owner not in FIRST_PARTY_OWNERS and owner != repo.full_name.split("/")[0]


def _unpinned(uses: str, repo: RepoConfig) -> bool:
    ref = uses.split("@", 1)[1]
    return _third_party(uses, repo) and not SHA_RE.match(ref)


def _parse_workflow(
    repo: RepoConfig, doc: SourceDoc, wf_rel: str, caller: JobInfo | None = None
) -> list[JobInfo]:
    """Jobs of one workflow. With a caller, the workflow is a reusable one: its jobs
    run on the caller's trigger, with at most the caller's permissions, and see the
    caller's inputs."""
    data = doc.data or {}
    triggers = caller.triggers if caller else _triggers(data.get("on"))
    wf_perms = data.get("permissions")
    inputs = caller.calls[2] if caller and caller.calls else {}
    jobs = []
    for job_id, job in (data.get("jobs") or {}).items():
        job = job or {}
        jptr = pointer("jobs", job_id)
        env = job.get("environment")
        if isinstance(env, dict):
            env = env.get("name")
        perms = job.get("permissions", wf_perms)
        if caller is None:
            id_token = _id_token(perms)
        else:
            id_token = caller.id_token and (perms is None or _id_token(perms))
        info = JobInfo(
            key=f"{caller.key}>{wf_rel}#{job_id}"
            if caller
            else f"{repo.full_name}:{wf_rel}#{job_id}",
            repo=repo,
            workflow_path=wf_rel,
            job_id=job_id,
            triggers=triggers,
            environment=str(env) if env else None,
            id_token=id_token,
            runs_on=_labels(job.get("runs-on")),
            called_by=caller.key if caller else None,
        )
        call = str(job.get("uses") or "")
        if call.startswith("./") and call.endswith((".yml", ".yaml")):
            info.calls = (call[2:], jptr + "/uses", dict(job.get("with") or {}))
        elif "@" in call and _unpinned(call, repo):
            # A reusable workflow from another repo, pinned to a tag its owner can move.
            info.unpinned.append((call, jptr + "/uses"))
        untrusted_trigger = bool(set(triggers) & UNTRUSTED_TRIGGERS)
        for i, step in enumerate(job.get("steps") or []):
            sptr = f"{jptr}/steps/{i}"
            uses = str(step.get("uses") or "")
            with_ = {k: _expand(str(v), inputs) for k, v in (step.get("with") or {}).items()}
            if uses and not uses.startswith(("./", "docker://")) and "@" in uses:
                name = uses.split("@", 1)[0]
                if _unpinned(uses, repo):
                    info.unpinned.append((uses, sptr + "/uses"))
                elif _third_party(uses, repo):
                    info.pinned.append((uses, sptr + "/uses"))
                if name == CHECKOUT and untrusted_trigger:
                    ref_val = str(with_.get("ref") or "")
                    if HEAD_CHECKOUT.search(ref_val) or FORK_REPO.search(
                        str(with_.get("repository") or "")
                    ):
                        reason = f"{'/'.join(triggers)} checks out the pull request head"
                        guard = checkout_guard(uses, with_, triggers)
                        if guard == "allowed":
                            info.untrusted_reasons.append((reason, sptr))
                        elif guard == "unknown":
                            info.maybe_untrusted.append(
                                (
                                    f"{reason} with an actions/checkout commit Foothold cannot "
                                    "date; releases since 2026-06 refuse fork code unless "
                                    "allow-unsafe-pr-checkout is true",
                                    sptr,
                                )
                            )
                if name == SCRIPT_ACTION and untrusted_trigger:
                    m = INJECTABLE.search(str(with_.get("script") or ""))
                    if m:
                        info.untrusted_reasons.append(
                            (
                                f"untrusted `{m.group(0)}` expanded inside github-script",
                                sptr + "/with/script",
                            )
                        )
                if name == OIDC_ACTION and with_.get("role-to-assume"):
                    info.roles.append((str(with_["role-to-assume"]), sptr + "/with/role-to-assume"))
            gate = _agent_gate(uses, with_, step, job, triggers)
            if gate is not None:
                info.agents.append((uses.split("@", 1)[0], gate, sptr))
            run = _expand(str(step.get("run") or ""), inputs)
            if "workflow_run" in triggers:
                _workflow_run_inputs(info, uses, with_, run, sptr)
            # Under plain `pull_request`, fork code already runs with a read-only token
            # and no OIDC token, so an injected expression adds nothing for an outsider.
            if untrusted_trigger:
                m = INJECTABLE.search(run)
                if m:
                    info.untrusted_reasons.append(
                        (f"untrusted `{m.group(0)}` expanded inside run:", sptr + "/run")
                    )
                f = RUN_FETCH.search(run)
                if f:
                    info.untrusted_reasons.append(
                        (
                            f"`{f.group(0).strip()}` fetches the pull request head in run:",
                            sptr + "/run",
                        )
                    )
        jobs.append(info)
    return jobs


def _agent_gate(uses: str, with_: dict, step: dict, job: dict, triggers: dict) -> str | None:
    """For a coding-agent step an outsider can start, the input that opens it to them
    ("" when the action has no gate); None when outsiders cannot start it."""
    name = uses.split("@", 1)[0]
    if name not in AGENT_ACTIONS or not set(triggers) & OUTSIDER_TRIGGERS:
        return None
    gates = AGENT_ACTIONS[name]
    if not gates:
        # No input restricts the action; a workflow can still check the author.
        cond = " ".join(str(x.get("if") or "") for x in (step, job))
        return None if "author_association" in cond else ""
    for key, opened in gates.items():
        value = str(with_.get(key) or "").strip().lower()
        if not value:
            continue
        if opened == "*" and "*" in [v.strip() for v in value.split(",")]:
            return key
        if opened != "*" and value == opened:
            if key == "allow_fork_prs" and not {"pull_request", "pull_request_target"} & set(
                triggers
            ):
                continue
            return key
    return None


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
        jobs: list[JobInfo] = []
        for path in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
            doc = load(path, cfg.root)
            wf_rel = path.relative_to(cfg.root / repo.path).as_posix()
            layer.docs[f"{repo.full_name}:{wf_rel}"] = doc
            jobs.extend(_parse_workflow(repo, doc, wf_rel))
        jobs = _with_calls(repo, jobs, layer)
        _settle_workflow_run(repo, jobs, layer)
        layer.jobs.extend(jobs)
    return layer


def _workflow_run_inputs(info: JobInfo, uses: str, with_: dict, run: str, sptr: str) -> None:
    name = uses.split("@", 1)[0]
    if name == CHECKOUT and WR_HEAD.search(str(with_.get("ref") or "")):
        guard = checkout_guard(uses, with_, {"workflow_run": {}})
        if guard == "allowed":
            info.run_inputs.append(
                ("checkout", "checks out the triggering run's head commit", sptr)
            )
        elif guard == "unknown":
            info.run_inputs.append(
                (
                    "artifact",
                    "checks out the triggering run's head commit with an actions/checkout "
                    "commit Foothold cannot date",
                    sptr,
                )
            )
    m = WR_INJECT.search(run)
    if m:
        info.run_inputs.append(
            (
                "inject",
                f"`{m.group(0)}` from the triggering run expanded inside run:",
                sptr + "/run",
            )
        )
    from_run = "workflow_run" in " ".join(str(v) for v in with_.values())
    if (name in ARTIFACT_ACTIONS and (from_run or name.startswith("dawidd6/"))) or (
        "gh run download" in run and "workflow_run" in run
    ):
        info.run_inputs.append(("artifact", "downloads artifacts from the triggering run", sptr))


def _settle_workflow_run(repo: RepoConfig, jobs: list[JobInfo], layer: GithubLayer) -> None:
    """Decide whether a fork controls what each workflow_run job takes from the run
    that triggered it: yes when a triggering workflow runs on pull_request."""
    by_name: dict[str, dict] = {}
    for key, doc in layer.docs.items():
        if not key.startswith(repo.full_name + ":"):
            continue
        triggers = _triggers((doc.data or {}).get("on"))
        wf_rel = key.split(":", 1)[1]
        by_name[str((doc.data or {}).get("name") or wf_rel)] = triggers
        by_name[wf_rel] = triggers
    for job in jobs:
        if not job.run_inputs:
            continue
        listed = (job.triggers.get("workflow_run") or {}).get("workflows") or []
        sources = [by_name.get(str(n)) for n in listed]
        if sources and all(t is not None for t in sources):
            if not any("pull_request" in t for t in sources):
                continue  # only trusted runs trigger it
            for kind, reason, ptr in job.run_inputs:
                if kind == "artifact":
                    # Whether the job then runs or expands the files is not checked.
                    job.maybe_untrusted.append(
                        (f"{reason}, which a fork pull request controls", ptr)
                    )
                else:
                    job.untrusted_reasons.append((f"workflow_run {reason}", ptr))
        else:
            for _, reason, ptr in job.run_inputs:
                job.maybe_untrusted.append(
                    (f"{reason}; the triggering workflow is not in this input", ptr)
                )


MAX_CALL_DEPTH = 4


def _with_calls(repo: RepoConfig, jobs: list[JobInfo], layer: GithubLayer) -> list[JobInfo]:
    """Add each reusable workflow's jobs once per caller, in the caller's context. A
    workflow that only runs on workflow_call and has a caller here is not listed on
    its own: it never runs on its own."""
    called = {j.calls[0] for j in jobs if j.calls}
    out = [
        j for j in jobs if not (j.workflow_path in called and set(j.triggers) == {"workflow_call"})
    ]
    frontier = [j for j in out if j.calls]
    for _ in range(MAX_CALL_DEPTH):
        nxt = []
        for caller in frontier:
            doc = layer.docs.get(f"{repo.full_name}:{caller.calls[0]}")
            if doc is None:
                layer.notes.append(f"{caller.key} calls {caller.calls[0]}, which is not there")
                continue
            callee = _parse_workflow(repo, doc, caller.calls[0], caller)
            out.extend(callee)
            nxt.extend(j for j in callee if j.calls)
        frontier = nxt
    return out


def _ev(doc: SourceDoc, ptr: str, text: str) -> Evidence:
    return Evidence(doc.path, ptr, text, doc.line(ptr))


def scout(cfg: Config, graph: Graph, aws: AwsLayer | None) -> GithubLayer:
    layer = load_jobs(cfg)
    runners, runner_doc = load_runners(cfg)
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
            called_by=job.called_by,
        )
        graph.add_edge(
            "HAS_JOB", wf_ref, job_ref, evidence=[_ev(doc, pointer("jobs", job.job_id), job.key)]
        )

        # Outsiders: anyone on GitHub, for public repos with untrusted triggers.
        outsider_gate = environment_gate(cfg, job, _run_branches(job))
        for reasons, base_verdict, disc in (
            (job.untrusted_reasons, "reachable", "untrusted-trigger"),
            (job.maybe_untrusted, "unknown", "untrusted-artifact"),
        ):
            if not reasons or job.repo.visibility != "public":
                continue
            gate_verdict, gate, gate_ev = outsider_gate
            if gate_verdict == "unreachable":
                continue
            anyone = graph.add_node(
                "Identity", ANYONE, name="Any GitHub user", kind="external", foothold=True
            )
            via = "; ".join(r for r, _ in reasons)
            graph.add_edge(
                "CAN_RUN_CODE_IN",
                anyone,
                job_ref,
                verdict=combine_verdicts(base_verdict, gate_verdict),
                evidence=[_ev(doc, p, r) for r, p in reasons] + gate_ev,
                discriminator=disc,
                via=f"{via}; {gate}" if gate else via,
            )

        # AG-002: a coding agent in the job that an outsider can start and instruct.
        if job.agents and job.repo.visibility == "public":
            gate_verdict, gate, gate_ev = outsider_gate
            if gate_verdict != "unreachable":
                anyone = graph.add_node(
                    "Identity", ANYONE, name="Any GitHub user", kind="external", foothold=True
                )
                for action, opened_by, sptr in job.agents:
                    agent_ref = graph.add_node(
                        "Agent",
                        f"agent:ci:{job.key}:{action}",
                        name=f"{action.rsplit('/', 1)[-1]} in {job.job_id}",
                        product=action.rsplit("/", 1)[-1],
                        surface="ci",
                        evidence=f"{doc.path}:{doc.line(sptr)}",
                    )
                    graph.add_edge(
                        "RUNS_IN",
                        agent_ref,
                        job_ref,
                        evidence=[_ev(doc, sptr + "/uses", f"uses: {action}")],
                    )
                    triggers = ", ".join(sorted(set(job.triggers) & OUTSIDER_TRIGGERS))
                    if opened_by:
                        ptr = f"{sptr}/with/{opened_by}"
                        why = f"{action} with {opened_by} set, on {triggers}"
                    else:
                        ptr = sptr + "/uses"
                        why = f"{action} checks no author, on {triggers}"
                    graph.add_edge(
                        "CAN_INSTRUCT",
                        anyone,
                        agent_ref,
                        verdict="unknown",
                        evidence=[_ev(doc, ptr, why), *gate_ev],
                        discriminator="ci-agent",
                        detail=INSTRUCT_DETAIL,
                        via=f"{why}; {gate}" if gate else why,
                        gate_input=opened_by,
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
            runs = _push_runs_code(job, edge.props.get("branches") or ["*"])
            if runs is None:
                continue
            via, run_branches = runs
            verdict, gate, gate_ev = environment_gate(cfg, job, run_branches)
            if verdict == "unreachable":
                continue
            graph.add_edge(
                "CAN_RUN_CODE_IN",
                edge.src,
                job_ref,
                verdict=verdict,
                evidence=[graph.evidence[k] for k in edge.evidence]
                + [_ev(doc, "/on", f"{wf_key} triggers: {', '.join(job.triggers)}")]
                + gate_ev,
                discriminator="push",
                via=f"{via}; {gate}" if gate else via,
            )

        # Self-hosted runners: whoever runs code in the job runs it on that machine.
        if self_hosted(job) or any(r.takes(job) for r in runners):
            _runner_edges(graph, layer, job, job_ref, doc, runners, runner_doc)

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


def _runner_edges(
    graph: Graph,
    layer: GithubLayer,
    job: JobInfo,
    job_ref: tuple[str, str],
    doc: SourceDoc,
    runners: list[Runner],
    runner_doc: SourceDoc | None,
) -> None:
    ptr = pointer("jobs", job.job_id, "runs-on")
    labels = ", ".join(job.runs_on)
    matches = [r for r in runners if r.takes(job)]
    if not matches and self_hosted(job):
        layer.notes.append(
            f"{job.key} runs on a self-hosted runner ({labels}); no identity in "
            "identities.yml declares that runner, so its machine is not in the graph"
        )
        return
    for runner in matches:
        machine = ("Identity", runner.identity)
        if graph.node(*machine) is None:
            continue
        runner_ev = _ev(runner_doc, runner.pointer, f"{runner.identity} is a runner for {labels}")
        graph.add_edge(
            "RUNS_ON",
            job_ref,
            machine,
            evidence=[_ev(doc, ptr, f"runs-on: {labels}"), runner_ev],
        )
        # A pull request from a fork runs its own code in the job, on this machine. It
        # gets no secrets or OIDC token, but the machine keeps whatever it holds.
        if job.repo.visibility == "public" and "pull_request" in job.triggers:
            anyone = graph.add_node(
                "Identity", ANYONE, name="Any GitHub user", kind="external", foothold=True
            )
            graph.add_edge(
                "CAN_RUN_CODE_IN",
                anyone,
                machine,
                evidence=[_ev(doc, "/on", f"{job.key} runs on pull_request"), runner_ev],
                discriminator=f"fork-pr:{job.key}",
                via=(
                    f"a fork pull request to public {job.repo.full_name} runs {job.key} on "
                    "this self-hosted runner"
                ),
            )


def _push_runs_code(job: JobInfo, branches: list[str]) -> tuple[str, list[str] | None] | None:
    """Does pushing to one of these branches run the pusher's code in this job?

    Returns how, and the branches the run's ref can be: None for a pull request,
    whose ref is refs/pull/<n>/merge rather than a branch.
    """
    for trig, spec in job.triggers.items():
        if trig == "pull_request":
            return "opens a pull request from a pushed branch", None
        if trig == "pull_request_target" and job.untrusted_reasons:
            return (
                "opens a pull request; the job checks out its head",
                [job.repo.default_branch],
            )
        if trig == "push":
            wanted = (spec or {}).get("branches") or ["*"]
            hit = [a for a in branches if any(globs_overlap(a, b) for b in wanted)]
            if hit:
                return f"pushes to a branch matching {wanted}", hit
    return None


def environment_gate(
    cfg: Config, job: JobInfo, run_branches: list[str] | None
) -> tuple[Verdict, str, list[Evidence]]:
    """What the job's deployment environment does to a run on these branches.

    A branch policy stops runs from other refs, including every pull_request run.
    Required reviewers hold the run until someone approves it, which Foothold
    cannot predict, so the hop becomes unknown.
    """
    env = job.repo.environments.get(job.environment or "")
    if env is None:
        return "reachable", "", []
    ev = [_ev(cfg.doc, env.pointer, f"environment {env.name} protection rules")]
    if env.branches is not None:
        allowed = run_branches is not None and any(
            globs_overlap(a, b) for a in run_branches for b in env.branches
        )
        if not allowed:
            return "unreachable", f"environment {env.name} deploys only from {env.branches}", ev
    if env.reviewers:
        who = ", ".join(env.reviewers)
        return "unknown", f"environment {env.name} waits for approval by {who}", ev
    return "reachable", "", ev


def _run_branches(job: JobInfo) -> list[str] | None:
    """Branches the ref of an outsider-triggered run can be."""
    if set(job.triggers) <= {"pull_request"}:
        return None
    return [job.repo.default_branch]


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
