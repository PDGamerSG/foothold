"""Scan one public GitHub repository's workflows, with no cloud data.

The full scan joins identities, workflows and AWS IAM. For a repository on its own, Foothold can
still answer the CI half of the question: who can make which job run their code, and what that
job holds. The targets ("crown jewels" of this mode) are what a job hands to the code it runs:

- the repository secrets it reads,
- a GITHUB_TOKEN with write scopes,
- a cloud role it assumes through OIDC (the cloud side is not scanned, so that hop is unknown),
- a self-hosted runner it runs on.

Footholds are any GitHub user (when an outside event can start the job or reach its inputs),
the maintainer of each third-party action used by tag, and an AI agent anyone can instruct.
Every hop carries the workflow file and line it comes from. The graph goes into a Relate store,
so the catalog's named queries (choke points, blast radius, exposure) run on it unchanged.

`fetch_workflows` is the only part that uses the network; `scan_workflows` is offline.
"""

from __future__ import annotations

import json
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from foothold import pivots, queries, workflow_rules
from foothold.config import Config, RepoConfig
from foothold.model import Evidence, Graph
from foothold.scouts import github
from foothold.sourcemap import SourceDoc, pointer
from foothold.store import open_store, query, write_graph

REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
# A commit SHA, tag or branch: git's ref rules, narrowed to the characters real refs use.
REF_RE = re.compile(r"^[A-Za-z0-9._/+-]{1,200}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
API = "https://api.github.com"
MAX_FILES = 50
MAX_BYTES = 256 * 1024
TIMEOUT = 15.0
SECRET_RE = re.compile(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)")
CLOUD_LOGIN = {
    "google-github-actions/auth": "Google Cloud",
    "azure/login": "Azure",
    "aws-actions/configure-aws-credentials": "AWS",
}
ANYONE = ("Identity", "github:anyone")
# Actions whose tags were moved to malicious commits in public incidents (2025 to 2026).
COMPROMISED = {
    "tj-actions/changed-files": (
        "tags repointed to a secret-dumping commit, March 2025 (CVE-2025-30066)"
    ),
    "tj-actions/eslint-changed-files": "same maintainer account as tj-actions/changed-files, 2025",
    "reviewdog/action-setup": "tag repointed in March 2025, the likely start of tj-actions",
    "aquasecurity/trivy-action": "tags force-pushed on 2026-03-19 (CVE-2026-33634)",
}
CURL_PIPE = re.compile(r"(curl|wget)[^|\n]*\|\s*(sudo\s+)?(ba|z)?sh\b")
# CI agent inputs that let the model act without its own guard rails (octoscan, sisakulint).
UNSAFE_AGENT = re.compile(
    r"--dangerously-skip-permissions|--permission-mode[ =]+bypassPermissions"
    r"|--allowedTools[ =]+[\"']?[^\n]*\bBash(\(\*\))?(?![(\w])"
)
UNSAFE_CODEX = {"sandbox": "danger-full-access", "safety-strategy": "unsafe"}
STEP_OUTPUT = re.compile(r"\$\{\{\s*steps\.([A-Za-z0-9_-]+)\.outputs\.")
PRT_NOTE = (
    " Since 2026-12-02 GitHub blocks pull_request_target in public repositories unless an "
    "Actions policy allows it; the policy is not in the files."
)
QUERIES = ("choke-points", "choke-edges", "exposure", "who-can-reach")


class RepoScanError(Exception):
    """A repository that cannot be fetched or scanned. code is one of not_found,
    private_or_missing, rate_limited, too_large, upstream, bad_repo, bad_ref."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def check_repo(repo: str) -> str:
    repo = repo.strip()
    if not REPO_RE.match(repo):
        raise RepoScanError("bad_repo", "give a repository as owner/name")
    return repo


def check_ref(ref: str) -> str:
    """A commit SHA, tag or branch name as git allows it, so it is safe in an API path."""
    ref = ref.strip()
    if (
        not REF_RE.match(ref)
        or ".." in ref
        or "//" in ref
        or ref.startswith(("/", "-", "."))
        or ref.endswith(("/", ".", ".lock"))
    ):
        raise RepoScanError("bad_ref", "give a commit SHA, tag or branch name")
    return ref


# --- Fetch (network) ---------------------------------------------------------------------


def _get(
    url: str, token: str | None, deadline: float, raw: bool = False, accept: str | None = None
) -> Any:
    if not url.startswith(API + "/"):
        raise RepoScanError("upstream", "only api.github.com is used")
    left = deadline - time.monotonic()
    if left <= 0:
        raise RepoScanError("upstream", "GitHub did not answer in time")
    headers = {
        "Accept": accept
        or ("application/vnd.github.raw" if raw else "application/vnd.github+json"),
        "User-Agent": "foothold-repo-scan",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=min(left, TIMEOUT)) as res:
            body = res.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RepoScanError("not_found", "no such public repository or file") from None
        if exc.code == 422 and "/commits/" in url:
            raise RepoScanError("not_found", "no such commit, tag or branch") from None
        if exc.code in (403, 429) and exc.headers.get("x-ratelimit-remaining") == "0":
            raise RepoScanError(
                "rate_limited", "GitHub's rate limit is used up; try later"
            ) from None
        raise RepoScanError("upstream", f"GitHub answered {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RepoScanError("upstream", f"GitHub is not reachable: {exc}") from None
    if len(body) > MAX_BYTES:
        raise RepoScanError("too_large", f"a file is over {MAX_BYTES // 1024} KiB")
    return body.decode("utf-8", "replace") if raw or accept else json.loads(body)


def _commit_sha(repo: str, ref: str, token: str | None, deadline: float) -> str:
    """The commit a SHA, tag or branch names (an annotated tag is followed to its commit)."""
    url = f"{API}/repos/{repo}/commits/{urllib.parse.quote(ref, safe='/')}"
    sha = str(_get(url, token, deadline, accept="application/vnd.github.sha")).strip()
    if not SHA_RE.match(sha):
        raise RepoScanError("upstream", f"GitHub did not name a commit for {ref}")
    return sha


def fetch_workflows(repo: str, token: str | None = None, ref: str | None = None) -> dict:
    """The workflow files of a public repository at the head of its default branch, or at ref
    (a commit SHA, tag or branch) when given: {"files": {".github/workflows/x.yml": text}, "sha",
    "ref", "default_branch", "fork", "private"}. sha is always the full commit scanned."""
    repo = check_repo(repo)
    if ref is not None:
        ref = check_ref(ref)
    deadline = time.monotonic() + TIMEOUT
    meta = _get(f"{API}/repos/{repo}", token, deadline)
    if meta.get("private") or meta.get("visibility", "public") != "public":
        raise RepoScanError("private_or_missing", "only public repositories are scanned")
    branch = meta.get("default_branch") or "main"
    if ref is None:
        head = _get(f"{API}/repos/{repo}/git/ref/heads/{branch}", token, deadline)
        sha = (head.get("object") or {}).get("sha", "")
    else:
        sha = _commit_sha(repo, ref, token, deadline)
    try:
        listing = _get(f"{API}/repos/{repo}/contents/.github/workflows?ref={sha}", token, deadline)
    except RepoScanError as exc:
        if exc.code != "not_found":
            raise
        listing = []
    items = [
        x for x in listing if x.get("type") == "file" and x["name"].endswith((".yml", ".yaml"))
    ]
    if len(items) > MAX_FILES:
        raise RepoScanError("too_large", f"more than {MAX_FILES} workflow files")
    for x in items:
        if int(x.get("size") or 0) > MAX_BYTES:
            raise RepoScanError("too_large", f"{x['path']} is over {MAX_BYTES // 1024} KiB")

    def one(x: dict) -> tuple[str, str]:
        url = f"{API}/repos/{repo}/contents/{x['path']}?ref={sha}"
        return x["path"], _get(url, token, deadline, raw=True)

    # Eight at a time: a repository with 50 workflows still fits in the time budget.
    with ThreadPoolExecutor(max_workers=8) as pool:
        files = dict(pool.map(one, items))
    return {
        "files": files,
        "sha": sha,
        "ref": ref or branch,
        "default_branch": branch,
        "fork": bool(meta.get("fork")),
        "private": False,
    }


# --- Scan (offline) ----------------------------------------------------------------------


@dataclass
class Check:
    id: str
    severity: str  # high, medium, low
    title: str
    job: str
    file: str
    line: int | None
    detail: str

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _job_data(doc: SourceDoc, job_id: str) -> dict:
    return ((doc.data or {}).get("jobs") or {}).get(job_id) or {}


def _write_scopes(perms: Any) -> list[str] | None:
    """Scopes the job's GITHUB_TOKEN may write, or None when the workflow sets nothing
    (the token then has the repository's default permissions, not visible in files)."""
    if perms is None:
        return None
    if perms == "write-all":
        return ["all"]
    if isinstance(perms, dict):
        return sorted(k for k, v in perms.items() if v == "write" and k != "id-token")
    return []


def _owner(uses: str) -> str:
    return uses.split("/", 1)[0].lower()


def _build(
    repo: str, root: Path, impostors: dict[str, str] | None = None
) -> tuple[Graph, list[Check], dict]:
    owner = repo.split("/")[0]
    impostors = impostors or {}
    cfg_repo = RepoConfig(repo, ".", "public", "main")
    cfg = Config(root=root, doc=None, org=owner, aws_account="000000000000", repos=[cfg_repo])
    layer = github.load_jobs(cfg)
    g = Graph()
    checks: list[Check] = []
    g.add_node(*ANYONE, name="Any GitHub user", layer="identity", foothold=True)
    ctxs: list[pivots.JobCtx] = []

    def ev(doc: SourceDoc, ptr: str, text: str) -> Evidence:
        return Evidence(doc.path, ptr, text, doc.line(ptr))

    for job in layer.jobs:
        doc = layer.docs.get(f"{repo}:{job.workflow_path}")
        if doc is None:
            continue
        jptr = pointer("jobs", job.job_id)
        jdata = _job_data(doc, job.job_id)
        name = f"{job.workflow_path.rsplit('/', 1)[-1]}#{job.job_id}"
        jref = g.add_node("Job", job.key, name=name, layer="ci", workflow=job.workflow_path)
        line = doc.line(jptr)

        outsider = bool(job.untrusted_reasons)
        for reason, ptr in job.untrusted_reasons:
            g.add_edge(
                "CAN_RUN_CODE_IN",
                ANYONE,
                jref,
                evidence=[ev(doc, ptr, reason)],
                discriminator=reason[:60],
            )
            prt = "pull_request_target" in job.triggers
            tool = workflow_rules.build_after(jdata, ptr) if "checks out" in reason else None
            then = f"; then `{tool}` runs the pull request's own scripts" if tool else ""
            checks.append(
                Check(
                    "outsider-runs-code",
                    "high",
                    "An outsider can run code in this job",
                    name,
                    doc.path,
                    doc.line(ptr),
                    reason + then + (PRT_NOTE if prt else ""),
                )
            )
        for reason, ptr in job.maybe_untrusted:
            g.add_edge(
                "CAN_RUN_CODE_IN",
                ANYONE,
                jref,
                verdict="unknown",
                evidence=[ev(doc, ptr, reason)],
                discriminator=reason[:60],
            )
            checks.append(
                Check(
                    "outsider-maybe-runs-code",
                    "medium",
                    "An outsider may be able to run code in this job",
                    name,
                    doc.path,
                    doc.line(ptr),
                    reason,
                )
            )
        for uses, ptr in job.unpinned:
            if _owner(uses) == owner.lower() or uses.startswith(("actions/", "github/")):
                continue
            action = uses.split("@", 1)[0]
            mref = g.add_node(
                "Identity",
                f"maintainer:{action}",
                name=f"Maintainer of {action}",
                layer="identity",
                foothold=True,
            )
            g.add_edge(
                "CAN_RUN_CODE_IN",
                mref,
                jref,
                evidence=[ev(doc, ptr, f"{uses} is used by tag, not a commit SHA")],
            )
            checks.append(
                Check(
                    "unpinned-action",
                    "medium",
                    "Third-party action used by tag",
                    name,
                    doc.path,
                    doc.line(ptr),
                    f"{uses}: whoever controls the tag runs code here",
                )
            )
        for uses, ptr in job.pinned:
            why = impostors.get(_pin_key(uses))
            if why is None:
                continue
            action = uses.split("@", 1)[0]
            sha = uses.split("@", 1)[1]
            iref = g.add_node(
                "Identity",
                f"impostor:{action}@{sha}",
                name=f"Author of commit {sha[:7]} in the fork network of {action}",
                layer="identity",
                foothold=True,
            )
            g.add_edge(
                "CAN_RUN_CODE_IN",
                iref,
                jref,
                evidence=[ev(doc, ptr, f"{uses}: {why}")],
            )
            checks.append(
                Check(
                    "impostor-commit",
                    "high",
                    "Action pinned to a commit that is not in the action's own history",
                    name,
                    doc.path,
                    doc.line(ptr),
                    f"{uses}: {why}",
                )
            )
        for image, ptr in workflow_rules.images(jdata, jptr):
            if workflow_rules.image_pinned(image) or workflow_rules.official_image(image):
                continue
            iname = workflow_rules.image_name(image)
            if iname.lower().split("/")[-2:-1] == [owner.lower()]:
                continue  # the repository owner's own image
            mref = g.add_node(
                "Identity",
                f"publisher:{iname}",
                name=f"Publisher of {iname}",
                layer="identity",
                foothold=True,
            )
            g.add_edge(
                "CAN_RUN_CODE_IN",
                mref,
                jref,
                evidence=[ev(doc, ptr, f"{image} is used by tag, not a digest")],
            )
        for hit in workflow_rules.job_checks(doc.data or {}, job.job_id, jdata):
            checks.append(
                Check(
                    hit.id,
                    hit.severity,
                    hit.title,
                    name,
                    doc.path,
                    doc.line(hit.pointer),
                    hit.detail,
                )
            )
        for agent_uses, gate, ptr in job.agents:
            aref = g.add_node(
                "Agent",
                f"agent:{job.key}:{agent_uses}",
                name=f"{agent_uses} in {job.job_id}",
                layer="agent",
            )
            g.add_edge(
                "CAN_INSTRUCT",
                ANYONE,
                aref,
                verdict="unknown",
                evidence=[ev(doc, ptr, f"{agent_uses}: {gate}")],
            )
            g.add_edge("RUNS_IN", aref, jref, evidence=[ev(doc, ptr, f"{agent_uses} runs here")])
            checks.append(
                Check(
                    "agent-outsiders-instruct",
                    "high",
                    "An AI agent in this job reads text anyone can write",
                    name,
                    doc.path,
                    doc.line(ptr),
                    gate,
                )
            )

        agent_ids: dict[str, str] = {}  # step id -> agent action, for outputs used later
        instructable = bool(job.agents)
        for step_i, step in enumerate(jdata.get("steps") or []):
            step = step or {}
            uses = str(step.get("uses") or "")
            base = uses.split("@", 1)[0].lower()
            sptr = jptr + pointer("steps", step_i)
            if base in github.AGENT_ACTIONS:
                if step.get("id"):
                    agent_ids[str(step["id"])] = base
                with_ = {str(k): str(v) for k, v in (step.get("with") or {}).items()}
                unsafe = [
                    f"{k}: {v}"
                    for k, v in with_.items()
                    if (k in ("claude_args", "allowed_tools") and UNSAFE_AGENT.search(v))
                    or (k == "allowed_tools" and re.search(r"(^|,)\s*Bash\s*(,|$)", v))
                    or UNSAFE_CODEX.get(k) == v.strip()
                ]
                if unsafe:
                    checks.append(
                        Check(
                            "agent-unsandboxed",
                            "high" if instructable else "medium",
                            "AI agent runs without its permission checks or sandbox",
                            name,
                            doc.path,
                            doc.line(sptr + "/with"),
                            f"{base}: {'; '.join(unsafe)}; any shell command the model writes "
                            "runs with this job's token and secrets",
                        )
                    )
            for m in STEP_OUTPUT.finditer(str(step.get("run") or "")):
                if m.group(1) in agent_ids:
                    checks.append(
                        Check(
                            "agent-output-to-shell",
                            "high" if instructable else "medium",
                            "AI agent's output is pasted into a shell script",
                            name,
                            doc.path,
                            doc.line(sptr + "/run"),
                            f"steps.{m.group(1)}.outputs comes from {agent_ids[m.group(1)]}; "
                            "text the model was steered to write becomes shell code here; pass "
                            "it through env instead",
                        )
                    )
            if base in COMPROMISED:
                checks.append(
                    Check(
                        "known-compromised-action",
                        "high",
                        "Uses an action with a known compromise",
                        name,
                        doc.path,
                        doc.line(sptr + "/uses"),
                        f"{uses}: {COMPROMISED[base]}",
                    )
                )
            unsafe = (step.get("with") or {}).get("allow-unsafe-pr-checkout")
            if base == github.CHECKOUT and str(unsafe).strip().lower() == "true":
                outsider_trigger = bool(set(job.triggers) & github.CHECKOUT_GUARDED)
                checks.append(
                    Check(
                        "dangerous-checkout",
                        "high" if outsider_trigger else "medium",
                        "Turns off actions/checkout's refusal of fork code",
                        name,
                        doc.path,
                        doc.line(sptr + "/with/allow-unsafe-pr-checkout"),
                        "allow-unsafe-pr-checkout: true lets this step check out a fork's pull "
                        "request under pull_request_target or workflow_run, with the base "
                        "repository's token, secrets and cache",
                    )
                )
            run = str(step.get("run") or "")
            if CURL_PIPE.search(run):
                checks.append(
                    Check(
                        "curl-pipe-shell",
                        "medium",
                        "Downloads a script and runs it unchecked",
                        name,
                        doc.path,
                        doc.line(sptr + "/run"),
                        "a script fetched at run time runs with this job's token and secrets",
                    )
                )

        # What the job holds: secrets, a write token, cloud roles, its runner.
        body = json.dumps(jdata)
        held: list[str] = []
        for secret in sorted(set(SECRET_RE.findall(body)) - {"GITHUB_TOKEN"}):
            sref = g.add_node(
                "Resource",
                f"secret:{repo}:{secret}",
                name=f"secret {secret}",
                layer="data",
                crown_jewel=True,
                kind="secret",
            )
            g.add_edge(
                "ALLOWED",
                jref,
                sref,
                evidence=[ev(doc, jptr, f"uses secrets.{secret}")],
                actions=["read"],
            )
            held.append(f"secret {secret}")
        if jdata.get("secrets") == "inherit" or "toJSON(secrets)" in body.replace(" ", ""):
            sref = g.add_node(
                "Resource",
                f"secret:{repo}:*",
                name="every repository secret",
                layer="data",
                crown_jewel=True,
                kind="secret",
            )
            g.add_edge(
                "ALLOWED",
                jref,
                sref,
                evidence=[
                    ev(doc, jptr, "secrets: inherit or toJSON(secrets) hands over every secret")
                ],
            )
            held.append("every secret")
        wf_perms = (doc.data or {}).get("permissions")
        scopes = _write_scopes(jdata.get("permissions", wf_perms))
        ctx = pivots.JobCtx(
            key=job.key,
            ref=jref,
            name=name,
            doc=doc,
            jptr=jptr,
            data=jdata,
            triggers=job.triggers,
            outsider=outsider,
            write_scopes=scopes or [],
            runs_on=list(job.runs_on),
        )
        ctxs.append(ctx)
        if scopes:
            for scope in scopes:
                tref = g.add_node(
                    "Resource",
                    f"token:{repo}:{scope}",
                    name=f"GITHUB_TOKEN {scope}: write",
                    layer="data",
                    crown_jewel=True,
                    kind="token",
                )
                ptr = jptr + "/permissions" if "permissions" in jdata else "/permissions"
                g.add_edge(
                    "ALLOWED",
                    jref,
                    tref,
                    evidence=[ev(doc, ptr, f"{scope}: write")],
                    actions=["write"],
                )
            held.append("write token")
        elif scopes is None:
            checks.append(
                Check(
                    "no-permissions",
                    "low",
                    "No permissions block",
                    name,
                    doc.path,
                    line,
                    "the GITHUB_TOKEN gets the repository default, which may be write-all",
                )
            )
        for arn, ptr in job.roles:
            label = arn.rsplit("/", 1)[-1]
            if "${{" in arn:
                label = "from " + arn.replace("${{", "").replace("}}", "").strip()
            rref = g.add_node(
                "Resource",
                f"cloud:{arn}",
                name=f"AWS role {label}",
                layer="cloud",
                crown_jewel=True,
                kind="cloud-role",
                arn=arn,
            )
            g.add_edge(
                "ASSUMES_VIA_OIDC",
                jref,
                rref,
                verdict="unknown",
                evidence=[ev(doc, ptr, f"role-to-assume: {arn} (trust policy not scanned)")],
            )
            held.append("cloud role")
        if job.id_token and not job.roles:
            for step_i, step in enumerate(jdata.get("steps") or []):
                uses = str((step or {}).get("uses") or "").split("@", 1)[0].lower()
                cloud = CLOUD_LOGIN.get(uses)
                if cloud and cloud != "AWS":
                    sptr = jptr + pointer("steps", step_i, "uses")
                    cref = g.add_node(
                        "Resource",
                        f"cloud:{repo}:{cloud}",
                        name=f"{cloud} through OIDC",
                        layer="cloud",
                        crown_jewel=True,
                        kind="cloud-role",
                    )
                    g.add_edge(
                        "ASSUMES_VIA_OIDC",
                        jref,
                        cref,
                        verdict="unknown",
                        evidence=[ev(doc, sptr, f"{uses} logs in with the job's OIDC token")],
                    )
                    held.append(f"{cloud} login")
        if github.self_hosted(job):
            labels = ",".join(job.runs_on)
            rref = g.add_node(
                "Resource",
                f"runner:{repo}:{labels}",
                name=f"self-hosted runner ({labels})",
                layer="cloud",
                crown_jewel=True,
                kind="runner",
            )
            g.add_edge(
                "RUNS_ON", jref, rref, evidence=[ev(doc, jptr + "/runs-on", f"runs-on: {labels}")]
            )
            ctx.runner = rref
            held.append("self-hosted runner")
            checks.append(
                Check(
                    "self-hosted-runner",
                    "high" if outsider else "medium",
                    "Self-hosted runner in a public repository",
                    name,
                    doc.path,
                    doc.line(jptr + "/runs-on"),
                    "code from this job runs on a machine you keep, between jobs too",
                )
            )
        if outsider and held:
            checks.append(
                Check(
                    "outsider-reaches",
                    "high",
                    "Outsider-started job holds " + ", ".join(sorted(set(held))),
                    name,
                    doc.path,
                    line,
                    "a route from any GitHub user to what this job holds",
                )
            )
    for doc in layer.docs.values():
        for hit in workflow_rules.workflow_checks(doc.data or {}):
            wf_name = doc.path.rsplit("/", 1)[-1]
            checks.append(
                Check(
                    hit.id,
                    hit.severity,
                    hit.title,
                    wf_name,
                    doc.path,
                    doc.line(hit.pointer),
                    hit.detail,
                )
            )
    for hit in pivots.add(g, repo, ctxs, ANYONE):
        checks.append(
            Check(hit.id, hit.severity, hit.title, hit.job, hit.file, hit.line, hit.detail)
        )
    stats = {
        "workflows": len({j.workflow_path for j in layer.jobs}),
        "jobs": len(layer.jobs),
        "notes": layer.notes,
    }
    return g, checks, stats


FINDINGS = (
    queries.ROUTES + "WITH s, t, p, all(r IN relationships(p) WHERE r.verdict = 'reachable') AS ok "
    "WITH s, t, min(length(p)) AS hops, count(DISTINCT p) AS routes, "
    "max(CASE WHEN ok THEN 1 ELSE 0 END) AS sure "
    "RETURN s.key AS foothold_key, s.name AS foothold, t.key AS jewel_key, t.name AS jewel, "
    "t.kind AS kind, hops, routes, "
    "CASE WHEN sure = 1 THEN 'reachable' ELSE 'unknown' END AS verdict "
    "ORDER BY verdict DESC, hops, foothold, jewel"
)
ROUTE = (
    f"MATCH p = SHORTEST 1 (s:Identity {{key: $s}})-[:{queries.A}]->{{1,{queries.MAX_HOPS}}}"
    "(t:Resource {key: $t}) "
    "RETURN [n IN nodes(p) | coalesce(n.name, n.key)] AS route, "
    "[r IN relationships(p) | {type: type(r), verdict: r.verdict, evidence: r.evidence}] AS hops"
)


def _unparseable(path: str, text: str) -> Check | None:
    """A check for a workflow file this scanner cannot parse, or None when it parses.

    The file is left out so the rest of the repository is still scanned, but the check is high
    and the result is marked incomplete: GitHub's YAML parser is not PyYAML, so a file rejected
    here may still run there, and its routes would otherwise go unreported."""
    try:
        yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        line = mark.line + 1 if mark is not None else None
        why = str(getattr(exc, "problem", None) or exc).strip().splitlines()[0]
        return Check(
            "unparseable-workflow",
            "high",
            "Workflow file could not be parsed",
            "",
            path,
            line,
            f"{why}; nothing in this file was checked, so routes through it are not reported",
        )
    return None


def _graph(
    repo: str, files: dict[str, str], root: Path, impostors: dict[str, str] | None = None
) -> tuple[Graph, list[Check], dict]:
    """Write the workflow files under root (refusing any other path) and build their graph.
    A file that is not valid YAML is left out and reported as a check."""
    bad: list[Check] = []
    for path, text in files.items():
        rel = Path(path)
        if rel.is_absolute() or ".." in rel.parts or rel.parts[:2] != (".github", "workflows"):
            raise RepoScanError("bad_repo", f"not a workflow path: {path}")
        problem = _unparseable(path, text)
        if problem:
            bad.append(problem)
            continue
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    g, checks, stats = _build(repo, root, impostors)
    return g, checks + bad, stats


def _findings(db) -> list[dict]:
    """Routes from footholds to what jobs hold, also written as Finding nodes so the catalog's
    finding queries (exposure, the matrix) work."""
    findings = query(db, FINDINGS)
    for i, f in enumerate(findings):
        f["id"] = f"R-{i + 1:03d}"
    db.execute(
        "UNWIND $rows AS r MATCH (s:Identity {key: r.s}) MATCH (t:Resource {key: r.t}) "
        "MERGE (f:Finding {key: r.id}) SET f.verdict = r.verdict, f.hop_count = r.hops, "
        "f.repo = r.repo MERGE (f)-[:STARTS_AT]->(s) MERGE (f)-[:REACHES]->(t)",
        {
            "rows": [
                {
                    "id": f["id"],
                    "s": f["foothold_key"],
                    "t": f["jewel_key"],
                    "verdict": f["verdict"],
                    "hops": f["hops"],
                    "repo": f["jewel_key"].split(":")[1] if f["jewel_key"].count(":") > 1 else "",
                }
                for f in findings
            ]
        },
    )
    return findings


ORG_QUERIES = {
    "shared-footholds": (
        "Which footholds reach what jobs hold in the most repositories?",
        "MATCH (f:Finding)-[:STARTS_AT]->(s:Identity) MATCH (f)-[:REACHES]->(t:Resource) "
        "WITH s, collect(DISTINCT t.repo) AS repos, count(f) AS routes, "
        "sum(CASE WHEN t.kind = 'secret' THEN 1 ELSE 0 END) AS secrets "
        "RETURN s.name AS foothold, size(repos) AS repositories, routes, secrets, "
        "repos[0..6] AS some_repositories "
        "ORDER BY repositories DESC, routes DESC, foothold LIMIT 15",
    ),
    "secrets-at-risk": (
        "Which secrets can the most footholds reach, across every repository?",
        "MATCH (f:Finding)-[:REACHES]->(t:Resource {kind: 'secret'}) "
        "MATCH (f)-[:STARTS_AT]->(s:Identity) "
        "RETURN t.repo AS repository, t.name AS secret, count(DISTINCT s) AS footholds, "
        "max(CASE WHEN s.key = 'github:anyone' THEN 1 ELSE 0 END) = 1 AS from_anyone "
        "ORDER BY from_anyone DESC, footholds DESC, repository, secret LIMIT 20",
    ),
    "repo-choke-jobs": (
        "Which jobs, across every repository, do the most routes pass through?",
        queries.ROUTES + "UNWIND nodes(p)[1..-1] AS n WITH n, p WHERE n:Job "
        "WITH n.repo AS repository, n.name AS job, count(DISTINCT p) AS routes "
        "RETURN repository, job, routes ORDER BY routes DESC, repository, job LIMIT 15",
    ),
}


def _with_repo(g: Graph, repo: str) -> Graph:
    """Tag a repository's graph for the combined store: nodes carry the repository, and evidence
    files are prefixed with it so the same workflow path in two repositories stays apart."""
    out = Graph()
    for (label, key), node in g.nodes.items():
        props = dict(node.props)
        if label in ("Job", "Agent", "Resource"):
            props["repo"] = repo
        out.add_node(label, key, **props)
    renamed = {}
    for key, ev in g.evidence.items():
        moved = Evidence(f"{repo}/{ev.file}", ev.pointer, ev.excerpt, ev.line)
        renamed[key] = moved
    for e in g.edges.values():
        out.add_edge(
            e.type,
            e.src,
            e.dst,
            verdict=e.verdict,
            discriminator=e.discriminator,
            evidence=[renamed[k] for k in e.evidence if k in renamed],
            **e.props,
        )
    return out


def build_org_store(owner: str, repos: dict[str, dict[str, str]], out: str | Path) -> dict:
    """One Relate store for many repositories (full name -> workflow files): shared footholds
    (any GitHub user, the maintainer of an action used in several repositories) become one node,
    so cross-repository questions are single queries. Returns the org-level query results."""
    combined = Graph()
    with tempfile.TemporaryDirectory(prefix="foothold-org-") as tmp:
        for i, (repo, files) in enumerate(sorted(repos.items())):
            root = Path(tmp) / str(i)
            root.mkdir()
            g, _, _ = _graph(check_repo(repo), files, root)
            tagged = _with_repo(g, repo)
            for (label, key), node in tagged.nodes.items():
                combined.add_node(label, key, **node.props)
            for key, ev in tagged.evidence.items():
                combined.evidence.setdefault(key, ev)
            for k, e in tagged.edges.items():
                if k in combined.edges:
                    combined.edges[k].evidence.extend(
                        x for x in e.evidence if x not in combined.edges[k].evidence
                    )
                else:
                    combined.edges[k] = e
    write_graph(combined, out, {"input": owner, "mode": "repos", "repositories": len(repos)})
    with open_store(out) as db:
        findings = _findings(db)
        results = {
            name: {"question": q, "cypher": cypher, "rows": query(db, cypher)}
            for name, (q, cypher) in ORG_QUERIES.items()
        }
        size = {"nodes": db.node_count(), "relationships": db.relationship_count()}
    return {
        "owner": owner,
        "repositories": len(repos),
        "routes": len(findings),
        "graph": size,
        "queries": results,
    }


def scan_workflows(
    repo: str,
    files: dict[str, str],
    sha: str | None = None,
    impostors: dict[str, str] | None = None,
) -> dict:
    """Scan workflow files (path -> text) of one repository, offline. Thread-safe: each call
    works in its own temporary folder and store. impostors maps a pinned action
    ("owner/name@sha", see find_impostors) to why its commit is not in the action's history."""
    repo = check_repo(repo)
    with tempfile.TemporaryDirectory(prefix="foothold-repo-") as tmp:
        root = Path(tmp)
        g, checks, stats = _graph(repo, files, root, impostors)
        store = root / "repo.rl"
        write_graph(g, store, {"input": repo, "mode": "repo", "sha": sha or ""})
        with open_store(store) as db:
            findings = _findings(db)
            for f in findings:
                rows = query(db, ROUTE, {"s": f["foothold_key"], "t": f["jewel_key"]})
                f["route"] = rows[0]["route"] if rows else []
                evs = rows[0]["hops"] if rows else []
                f["evidence"] = [
                    _evidence(db, h["evidence"][0]) if h.get("evidence") else None for h in evs
                ]
                f["hop_types"] = [h["type"] for h in evs]
            results = {}
            for name in QUERIES:
                q = queries.CATALOG[name]
                params = {}
                if "jewel" in q.params:
                    first = next((f for f in findings if f["verdict"] == "reachable"), None)
                    if not first:
                        continue
                    params["jewel"] = first["jewel_key"]
                results[name] = {
                    "question": q.question,
                    "params": params,
                    "rows": queries.run(db, name, **params),
                }
            size = {"nodes": db.node_count(), "relationships": db.relationship_count()}
    order = {"high": 0, "medium": 1, "low": 2}
    # A reusable workflow is parsed once on its own and once per caller: keep one of each.
    checks = list({(c.id, c.file, c.line, c.detail): c for c in checks}.values())
    checks.sort(key=lambda c: (order[c.severity], c.file, c.line or 0, c.id))
    return {
        "repo": repo,
        "sha": sha or "",
        **stats,
        "graph": size,
        "footholds": sorted({f["foothold"] for f in findings}),
        "findings": findings,
        "checks": [c.as_dict() for c in checks],
        "queries": results,
        "summary": {
            "routes": len(findings),
            "reachable": sum(f["verdict"] == "reachable" for f in findings),
            "from_anyone": sum(f["foothold_key"] == ANYONE[1] for f in findings),
            "high": sum(c.severity == "high" for c in checks),
            "medium": sum(c.severity == "medium" for c in checks),
            "low": sum(c.severity == "low" for c in checks),
            # Files left out because they could not be parsed: the routes above may be incomplete.
            "unparsed": sorted(c.file for c in checks if c.id == "unparseable-workflow"),
        },
    }


def _evidence(db, key: str) -> dict | None:
    rows = query(
        db,
        "MATCH (e:Evidence {key: $k}) RETURN e.file AS file, e.line AS line, e.excerpt AS excerpt",
        {"k": key},
    )
    return rows[0] if rows else None


# --- Impostor commits (network) ----------------------------------------------------------

# A commit pushed to any fork of an action is also served under the action's own name, so
# `owner/action@<sha>` can run a stranger's code while looking pinned. This was used against
# trivy-action (2026-03) and actions-cool/issues-helper (2026-05).
PIN_RE = re.compile(
    r"""^\s*-?\s*uses:\s*['"]?([A-Za-z0-9-]+/[A-Za-z0-9._-]+)(?:/[^@\s'"]*)?@([0-9a-f]{40})\b""",
    re.M,
)
MAX_PINS = 40
BRANCHES_TO_COMPARE = 5


def _pin_key(uses: str) -> str:
    """owner/name@sha of a `uses:` value, without any path inside the action's repository."""
    name, sha = uses.split("@", 1)
    return "/".join(name.split("/")[:2]).lower() + "@" + sha.lower()


def _contains(
    action: str, branch: str, sha: str, token: str | None, deadline: float
) -> bool | None:
    """Whether sha is on branch of action (identical to its head, or behind it); None when
    GitHub's answer is too large to read (a comparison lists every changed file)."""
    url = f"{API}/repos/{action}/compare/{urllib.parse.quote(branch, safe='')}...{sha}?per_page=1"
    try:
        cmp = _get(url, token, deadline)
    except RepoScanError as exc:
        if exc.code == "not_found":
            return False
        if exc.code == "too_large":
            return None
        raise
    return cmp.get("status") in ("identical", "behind")


def _impostor(action: str, sha: str, token: str | None, deadline: float) -> str | None:
    """Why sha is not in action's own history, or None when it is (or cannot be told)."""
    try:
        meta = _get(f"{API}/repos/{action}", token, deadline)
        branch = meta.get("default_branch") or "main"
        on_default = _contains(action, branch, sha, token, deadline)
        if on_default is not False:
            return None  # on the default branch, or too far apart to tell: no claim
        tags = _get(f"{API}/repos/{action}/tags?per_page=100", token, deadline)
        if any((t.get("commit") or {}).get("sha") == sha for t in tags):
            return None
        branches = _get(f"{API}/repos/{action}/branches?per_page=100", token, deadline)
        if any((b.get("commit") or {}).get("sha") == sha for b in branches):
            return None
        # Release branches (v1, releases/v2) often hold the built action: check a few.
        names = [b["name"] for b in branches if b.get("name") != branch]
        names.sort(key=lambda n: (not re.match(r"^(v\d|release)", n), n))
        for name in names[:BRANCHES_TO_COMPARE]:
            if _contains(action, name, sha, token, deadline):
                return None  # on that branch (None, cannot tell, moves on)
        # GitHub answers 404 for a commit that exists nowhere: that is a broken pin, not
        # an impostor, and the run fails on its own.
        _get(
            f"{API}/repos/{action}/commits/{sha}",
            token,
            deadline,
            accept="application/vnd.github.sha",
        )
    except RepoScanError as exc:
        if exc.code in ("not_found", "private_or_missing", "upstream"):
            return None
        raise
    return (
        f"commit {sha[:7]} is not on {action}'s default branch ({branch}), any of its tags or "
        f"branch heads, or {min(len(names), BRANCHES_TO_COMPARE)} other branches compared; "
        "GitHub serves it from a fork, whose author decides what runs"
    )


def find_impostors(
    files: dict[str, str], token: str | None = None, owner: str | None = None
) -> tuple[dict[str, str], list[str]]:
    """The SHA-pinned third-party actions in files whose commit is not in the action's own
    history: ({"owner/name@sha": why}, notes). Needs the GitHub API: three to ten calls a pin."""
    pins = sorted(
        {
            f"{m.group(1).lower()}@{m.group(2)}"
            for text in files.values()
            for m in PIN_RE.finditer(text)
            if m.group(1).split("/")[0].lower() not in ("actions", "github", (owner or "").lower())
        }
    )
    notes = []
    if len(pins) > MAX_PINS:
        notes.append(f"impostor-commit: checked the first {MAX_PINS} of {len(pins)} pinned actions")
        pins = pins[:MAX_PINS]
    deadline = time.monotonic() + max(TIMEOUT, 2 * len(pins))
    found: dict[str, str] = {}
    try:
        for pin in pins:
            action, sha = pin.split("@", 1)
            why = _impostor(action, sha, token, deadline)
            if why:
                found[pin] = why
    except RepoScanError as exc:
        notes.append(f"impostor-commit: stopped early ({exc.message})")
    return found, notes


def scan_repo(
    repo: str, token: str | None = None, ref: str | None = None, check_pins: bool | None = None
) -> dict:
    """Fetch a public repository's workflows from GitHub (at ref, or the default branch head)
    and scan them. With check_pins, SHA-pinned actions are also checked for impostor commits
    against the actions' current history; by default only with a token, since each pin costs
    several API calls and the anonymous limit is 60 an hour."""
    got = fetch_workflows(repo, token, ref)
    if check_pins is None:
        check_pins = bool(token)
    impostors, notes = (
        find_impostors(got["files"], token, repo.split("/")[0])
        if check_pins
        else ({}, ["impostor-commit: not checked (set GITHUB_TOKEN to check pinned actions)"])
    )
    out = scan_workflows(repo, got["files"], got["sha"], impostors)
    out["notes"] = list(out.get("notes") or []) + notes
    out.update(ref=got["ref"], default_branch=got["default_branch"], fork=got["fork"])
    return out
