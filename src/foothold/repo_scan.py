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
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from foothold import queries
from foothold.config import Config, RepoConfig
from foothold.model import Evidence, Graph
from foothold.scouts import github
from foothold.sourcemap import SourceDoc, pointer
from foothold.store import open_store, query, write_graph

REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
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
PRT_NOTE = (
    " Since 2026-12-02 GitHub blocks pull_request_target in public repositories unless an "
    "Actions policy allows it; the policy is not in the files."
)
QUERIES = ("choke-points", "choke-edges", "exposure", "who-can-reach")


class RepoScanError(Exception):
    """A repository that cannot be fetched or scanned. code is one of not_found,
    private_or_missing, rate_limited, too_large, upstream, bad_repo."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def check_repo(repo: str) -> str:
    repo = repo.strip()
    if not REPO_RE.match(repo):
        raise RepoScanError("bad_repo", "give a repository as owner/name")
    return repo


# --- Fetch (network) ---------------------------------------------------------------------


def _get(url: str, token: str | None, deadline: float, raw: bool = False) -> Any:
    if not url.startswith(API + "/"):
        raise RepoScanError("upstream", "only api.github.com is used")
    left = deadline - time.monotonic()
    if left <= 0:
        raise RepoScanError("upstream", "GitHub did not answer in time")
    headers = {
        "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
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
        if exc.code in (403, 429) and exc.headers.get("x-ratelimit-remaining") == "0":
            raise RepoScanError(
                "rate_limited", "GitHub's rate limit is used up; try later"
            ) from None
        raise RepoScanError("upstream", f"GitHub answered {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RepoScanError("upstream", f"GitHub is not reachable: {exc}") from None
    if len(body) > MAX_BYTES:
        raise RepoScanError("too_large", f"a file is over {MAX_BYTES // 1024} KiB")
    return body.decode("utf-8", "replace") if raw else json.loads(body)


def fetch_workflows(repo: str, token: str | None = None) -> dict:
    """The workflow files of a public repository at the head of its default branch:
    {"files": {".github/workflows/x.yml": text}, "sha", "default_branch", "fork", "private"}."""
    repo = check_repo(repo)
    deadline = time.monotonic() + TIMEOUT
    meta = _get(f"{API}/repos/{repo}", token, deadline)
    if meta.get("private") or meta.get("visibility", "public") != "public":
        raise RepoScanError("private_or_missing", "only public repositories are scanned")
    branch = meta.get("default_branch") or "main"
    ref = _get(f"{API}/repos/{repo}/git/ref/heads/{branch}", token, deadline)
    sha = (ref.get("object") or {}).get("sha", "")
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


def _build(repo: str, root: Path) -> tuple[Graph, list[Check], dict]:
    owner = repo.split("/")[0]
    cfg_repo = RepoConfig(repo, ".", "public", "main")
    cfg = Config(root=root, doc=None, org=owner, aws_account="000000000000", repos=[cfg_repo])
    layer = github.load_jobs(cfg)
    g = Graph()
    checks: list[Check] = []
    g.add_node(*ANYONE, name="Any GitHub user", layer="identity", foothold=True)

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
            checks.append(
                Check(
                    "outsider-runs-code",
                    "high",
                    "An outsider can run code in this job",
                    name,
                    doc.path,
                    doc.line(ptr),
                    reason + (PRT_NOTE if prt else ""),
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

        for step_i, step in enumerate(jdata.get("steps") or []):
            step = step or {}
            uses = str(step.get("uses") or "")
            base = uses.split("@", 1)[0].lower()
            sptr = jptr + pointer("steps", step_i)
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


def scan_workflows(repo: str, files: dict[str, str], sha: str | None = None) -> dict:
    """Scan workflow files (path -> text) of one repository, offline. Thread-safe: each call
    works in its own temporary folder and store."""
    repo = check_repo(repo)
    with tempfile.TemporaryDirectory(prefix="foothold-repo-") as tmp:
        root = Path(tmp)
        for path, text in files.items():
            rel = Path(path)
            if rel.is_absolute() or ".." in rel.parts or rel.parts[:2] != (".github", "workflows"):
                raise RepoScanError("bad_repo", f"not a workflow path: {path}")
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        g, checks, stats = _build(repo, root)
        store = root / "repo.rl"
        write_graph(g, store, {"input": repo, "mode": "repo", "sha": sha or ""})
        with open_store(store) as db:
            findings = query(db, FINDINGS)
            # Findings as nodes, so the catalog's finding queries (exposure, the matrix) work.
            db.execute(
                "UNWIND $rows AS r MATCH (s:Identity {key: r.s}) MATCH (t:Resource {key: r.t}) "
                "MERGE (f:Finding {key: r.id}) SET f.verdict = r.verdict, f.hop_count = r.hops "
                "MERGE (f)-[:STARTS_AT]->(s) MERGE (f)-[:REACHES]->(t)",
                {
                    "rows": [
                        {
                            "id": f"R-{i + 1:03d}",
                            "s": f["foothold_key"],
                            "t": f["jewel_key"],
                            "verdict": f["verdict"],
                            "hops": f["hops"],
                        }
                        for i, f in enumerate(findings)
                    ]
                },
            )
            for i, f in enumerate(findings):
                f["id"] = f"R-{i + 1:03d}"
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
        },
    }


def _evidence(db, key: str) -> dict | None:
    rows = query(
        db,
        "MATCH (e:Evidence {key: $k}) RETURN e.file AS file, e.line AS line, e.excerpt AS excerpt",
        {"k": key},
    )
    return rows[0] if rows else None


def scan_repo(repo: str, token: str | None = None) -> dict:
    """Fetch a public repository's workflows from GitHub and scan them."""
    got = fetch_workflows(repo, token)
    out = scan_workflows(repo, got["files"], got["sha"])
    out.update(default_branch=got["default_branch"], fork=got["fork"])
    return out
