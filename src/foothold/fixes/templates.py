"""Candidate fixes, generated per hop of an attack path.

Each template turns one hop into one or more concrete edits of the input files. A
template only proposes; the verifier decides whether the edit closes the path and
keeps every intended flow. Templates that cannot produce an exact edit (a multi-line
`run:` block, a wildcard action, an AWS-managed policy) skip the hop instead of
guessing.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from foothold.fixes.edits import Edit, JsonEdit, LineEdit
from foothold.iam.policy import Statement, wildcard_match
from foothold.iam.resource_policy import _label as resource_policy_label
from foothold.iam.rules import Technique, techniques
from foothold.model import Edge
from foothold.paths import Finding
from foothold.scouts.github import INJECTABLE, JobInfo, checkout_guard, oidc_subjects
from foothold.sourcemap import SourceDoc, pointer

if TYPE_CHECKING:
    from foothold.scan import Build

PLACEHOLDER_SHA = "0" * 40
SUB_KEY = "token.actions.githubusercontent.com:sub"
AWS_MANAGED = "arn:aws:iam::aws:policy/"

ShaResolver = Callable[[str, str], str | None]


@dataclass
class Candidate:
    id: str
    template: str
    title: str
    rationale: str
    edits: list[Edit]
    hop: str = ""  # ID of the edge this fix is meant to cut
    needs: list[str] = field(default_factory=list)  # manual inputs before merging


# ---- helpers -----------------------------------------------------------------


def _resolve(data: Any, ptr: str) -> Any:
    for tok in ptr.lstrip("/").split("/") if ptr else []:
        tok = tok.replace("~1", "/").replace("~0", "~")
        data = data[int(tok)] if isinstance(data, list) else data[tok]
    return data


def _text_lines(b: Build, file: str) -> list[str]:
    return (b.root / file).read_text().split("\n")


def _job_doc(b: Build, job: JobInfo) -> SourceDoc:
    return b.github.docs[f"{job.repo.full_name}:{job.workflow_path}"]


def _job(b: Build, key: str) -> JobInfo | None:
    return next((j for j in b.github.jobs if j.key == key), None)


def _short_job(job: JobInfo) -> str:
    return f"{job.repo.full_name}:{job.workflow_path.rsplit('/', 1)[-1]}#{job.job_id}"


def _replace_on_line(b: Build, doc: SourceDoc, line: int, old: str, new: str) -> LineEdit | None:
    lines = _text_lines(b, doc.path)
    if line < 1 or line > len(lines):
        return None
    text = lines[line - 1]
    if text.count(old) != 1:
        return None
    return LineEdit(doc.path, line, (text,), (text.replace(old, new),))


# ---- GitHub Actions: who can run code in a job --------------------------------


def _pin_action(b: Build, edge: Edge, job: JobInfo, resolve: ShaResolver | None) -> list[Candidate]:
    uses = edge.discriminator.removeprefix("unpinned:")
    ptr = next((p for u, p in job.unpinned if u == uses), None)
    if ptr is None:
        return []
    doc = _job_doc(b, job)
    name, ref = uses.split("@", 1)
    sha = resolve(name, ref) if resolve else None
    pinned = f"@{sha or PLACEHOLDER_SHA} # {ref}"
    edit = _replace_on_line(b, doc, doc.line(ptr) or 0, f"@{ref}", pinned)
    if edit is None:
        return []
    needs = []
    if sha is None:
        repo = "/".join(name.split("/")[:2])
        needs.append(
            f"replace the placeholder with the commit {name}@{ref} points to "
            f"(git ls-remote https://github.com/{repo} refs/tags/{ref})"
        )
    return [
        Candidate(
            id=f"pin-action:{name}@{_short_job(job)}",
            template="pin-action",
            title=f"Pin {name} to a commit SHA in {_short_job(job)}",
            rationale=(
                f"A tag like @{ref} can be moved by whoever controls {name}. A full commit "
                "SHA cannot, so a compromised maintainer no longer runs code in this job."
            ),
            edits=[edit],
            hop=edge.key,
            needs=needs,
        )
    ]


def _pr_target_to_pr(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    if "pull_request_target" not in job.triggers:
        return []
    doc = _job_doc(b, job)
    line = doc.line(pointer("on", "pull_request_target")) or doc.line(pointer("on"))
    edit = _replace_on_line(b, doc, line or 0, "pull_request_target", "pull_request")
    if edit is None:
        return []
    return [
        Candidate(
            id=f"pr-target-to-pr:{_short_job(job)}",
            template="pr-target-to-pr",
            title=f"Run {_short_job(job)} on pull_request instead of pull_request_target",
            rationale=(
                "Under pull_request, code from a fork runs with a read-only token and no "
                "OIDC token, so it cannot reach AWS. Pull requests from forks lose their "
                "previews; build those in a separate job that never runs pull request code."
            ),
            edits=[edit],
            hop=edge.key,
        )
    ]


def _checkout_with(b: Build, doc: SourceDoc, sptr: str, drop: set[str]) -> list[LineEdit] | None:
    """Edits that remove the keys in drop from a checkout step's with: block, and the
    block itself when nothing else is left in it. None when a key spans several lines."""
    step = _resolve(doc.data, sptr)
    with_ = step.get("with") or {}
    keys = [k for k in with_ if k in drop]
    with_line = doc.line(sptr + "/with")
    lines_of = {k: doc.line(sptr + "/with/" + k) for k in keys}
    if not keys or with_line is None or None in lines_of.values():
        return None
    lines = _text_lines(b, doc.path)
    for k, n in lines_of.items():
        if not lines[n - 1].lstrip().startswith(f"{k}:"):
            return None
    if set(with_) <= drop and sorted(lines_of.values()) == list(
        range(with_line + 1, with_line + 1 + len(keys))
    ):
        end = with_line + len(keys)
        return [LineEdit(doc.path, with_line, tuple(lines[with_line - 1 : end]), ())]
    # Bottom-up, so each edit's line number still holds when the earlier ones apply.
    return [
        LineEdit(doc.path, n, (lines[n - 1],), ()) for n in sorted(lines_of.values(), reverse=True)
    ]


def _checkout_base(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    doc = _job_doc(b, job)
    out = []
    for reason, sptr in job.untrusted_reasons:
        if "checks out" not in reason:
            continue
        edits = _checkout_with(b, doc, sptr, {"ref", "allow-unsafe-pr-checkout"})
        if not edits or not any("ref:" in line for e in edits for line in e.old):
            continue
        out.append(
            Candidate(
                id=f"checkout-base:{_short_job(job)}",
                template="checkout-base",
                title=f"Check out the base branch, not the pull request head, in {_short_job(job)}",
                rationale=(
                    "pull_request_target runs with the repository's secrets and OIDC token. "
                    "Checking out the base branch keeps pull request code out of that job."
                ),
                edits=edits,
                hop=edge.key,
            )
        )
        step = _resolve(doc.data, sptr)
        uses = str(step.get("uses") or "")
        with_ = dict(step.get("with") or {})
        with_.pop("allow-unsafe-pr-checkout", None)
        if "allow-unsafe-pr-checkout" in (step.get("with") or {}) and (
            checkout_guard(uses, with_, job.triggers) == "refused"
        ):
            edits = _checkout_with(b, doc, sptr, {"allow-unsafe-pr-checkout"})
            if edits:
                out.append(
                    Candidate(
                        id=f"checkout-guard:{_short_job(job)}",
                        template="checkout-guard",
                        title=(
                            "Let actions/checkout refuse fork pull request code in "
                            f"{_short_job(job)}"
                        ),
                        rationale=(
                            "actions/checkout v7 (and v6.1.0, v5.1.0, v4.4.0, v3.7.0, v2.8.0) "
                            "refuses fork pull request code under pull_request_target unless "
                            "allow-unsafe-pr-checkout is true. Without it, pull requests from "
                            "branches of the repository still check out their head."
                        ),
                        edits=edits,
                        hop=edge.key,
                    )
                )
    return out


def _env_name(expr: str) -> str:
    inner = expr.strip()[3:-2].strip()  # drop ${{ and }}
    parts = inner.split(".")
    if parts[:2] == ["github", "event"]:
        parts = parts[2:]
    elif parts[:1] == ["github"]:
        parts = parts[1:]
    return re.sub(r"[^A-Z0-9_]", "_", "_".join(parts).upper())


def _input_to_env(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    doc = _job_doc(b, job)
    out = []
    for reason, ptr in job.untrusted_reasons:
        if not ptr.endswith("/run") or "fetches" in reason:
            continue
        step_ptr = ptr.rsplit("/", 1)[0]
        step = _resolve(doc.data, step_ptr)
        run = str(step.get("run") or "")
        if "\n" in run or step.get("env"):
            continue  # multi-line scripts and existing env blocks need a human
        line_no = doc.line(ptr)
        if line_no is None:
            continue
        text = _text_lines(b, doc.path)[line_no - 1]
        col = text.find("run:")
        if col < 0:
            continue
        exprs = list(dict.fromkeys(m.group(0) for m in INJECTABLE.finditer(text)))
        if not exprs:
            continue
        new_line = text
        env_lines = [" " * col + "env:"]
        for expr in exprs:
            name = _env_name(expr)
            new_line = new_line.replace(expr, "${" + name + "}")
            env_lines.append(" " * (col + 2) + f"{name}: {expr}")
        out.append(
            Candidate(
                id=f"input-to-env:{_short_job(job)}:{line_no}",
                template="input-to-env",
                title=f"Pass untrusted input through env, not ${{{{ }}}}, in {_short_job(job)}",
                rationale=(
                    "An expression inside run: is pasted into the script before the shell "
                    "parses it, so a pull request title can carry shell commands. An "
                    "environment variable is only ever data."
                ),
                edits=[LineEdit(doc.path, line_no, (text,), (new_line, *env_lines))],
                hop=edge.key,
            )
        )
    return out


def _hosted_runner(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    """Move a job off a self-hosted runner, onto a fresh GitHub-hosted machine."""
    doc = _job_doc(b, job)
    line = doc.line(pointer("jobs", job.job_id, "runs-on"))
    if not line:
        return []
    text = _text_lines(b, doc.path)[line - 1]
    m = re.match(r"^(\s*runs-on:)\s*(\S.*)$", text)
    if m is None:
        return []  # the labels continue on the next lines; leave it to a human
    return [
        Candidate(
            id=f"hosted-runner:{_short_job(job)}",
            template="hosted-runner",
            title=f"Run {_short_job(job)} on a GitHub-hosted runner",
            rationale=(
                "A GitHub-hosted runner is a new machine for every job and holds nothing "
                "else. Code that runs in the job, including a fork's pull request, no "
                "longer lands on a machine with its own credentials."
            ),
            edits=[LineEdit(doc.path, line, (text,), (f"{m.group(1)} ubuntu-latest",))],
            hop=edge.key,
        )
    ]


def _runs_on(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    job = _job(b, edge.src[1])
    return _hosted_runner(b, edge, job) if job else []


# ---- AI agents: MCP servers and CI agents ---------------------------------------

PLACEHOLDER_VERSION = "0.0.0"


def _remove_server_env(b: Build, server_key: str) -> list[Candidate]:
    """Take a credential away from an MCP server by removing the env entry that names it."""
    server = b.agents.servers.get(server_key)
    if server is None:
        return []
    out = []
    for e in b.graph.edges_of("HOLDS"):
        var = e.props.get("env_var")
        if e.src != ("McpServer", server_key) or not var:
            continue
        out.append(
            Candidate(
                id=f"remove-mcp-env:{var}@{server.name}",
                template="remove-mcp-env",
                title=f"Remove {var} from MCP server {server.name}",
                rationale=(
                    f"MCP server {server.name} starts with {var} set, so it runs with "
                    f"{e.dst[1]}. Without it the server, and whatever code its package runs, "
                    "holds no cloud credential. Tools that need AWS then ask the user."
                ),
                edits=[JsonEdit(server.file, f"{server.pointer}/env/{var}", remove=True)],
                hop=e.key,
            )
        )
    return out


def _pin_mcp(b: Build, edge: Edge) -> list[Candidate]:
    server = b.agents.servers.get(edge.dst[1])
    if server is None or not server.package:
        return []
    doc = b.agents.docs.get(server.file)
    spec = _resolve(doc.data, server.pointer) if doc else None
    args = list((spec or {}).get("args") or [])
    idx = next((i for i, a in enumerate(args) if str(a).startswith(server.package)), None)
    if idx is None:
        return []
    runner = Path(server.command.split(" ", 1)[0]).name
    sep = "==" if runner in {"uvx", "pipx"} else "@"
    pinned = f"{server.package}{sep}{PLACEHOLDER_VERSION}"
    return [
        Candidate(
            id=f"pin-mcp:{server.package}@{server.name}",
            template="pin-mcp",
            title=f"Pin {server.package} to an exact version in MCP server {server.name}",
            rationale=(
                f"Without a version, {Path(server.command.split(' ', 1)[0]).name} fetches "
                f"whatever {server.package} its maintainer published last, every time the "
                "server starts. An exact version runs only the code you reviewed."
            ),
            edits=[JsonEdit(server.file, f"{server.pointer}/args/{idx}", pinned)],
            hop=edge.key,
            needs=[
                f"replace {PLACEHOLDER_VERSION} with the exact version of {server.package} "
                "you have reviewed"
            ],
        )
    ]


def _unpinned_mcp(b: Build, edge: Edge) -> list[Candidate]:
    return _remove_server_env(b, edge.dst[1]) + _pin_mcp(b, edge)


def _instruct(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    agent = edge.dst[1]
    if edge.discriminator == "toxic-flow":
        return [
            c for key in b.agents.agent_servers.get(agent, []) for c in _remove_server_env(b, key)
        ]
    if edge.discriminator != "ci-agent":
        return []
    gate_input = edge.props.get("gate_input")
    job_key = next(
        (e.dst[1] for e in b.graph.edges_of("RUNS_IN") if e.src == ("Agent", agent)), None
    )
    job = _job(b, job_key) if job_key else None
    if job is None or not gate_input:
        return []
    doc = _job_doc(b, job)
    out = []
    for action, opened_by, sptr in job.agents:
        if opened_by != gate_input or not agent.endswith(f":{action}"):
            continue
        line = doc.line(f"{sptr}/with/{gate_input}")
        text = _text_lines(b, doc.path)[line - 1] if line else ""
        if f"{gate_input}:" not in text:
            continue
        out.append(
            Candidate(
                id=f"agent-gate:{gate_input}@{_short_job(job)}",
                template="agent-gate",
                title=f"Remove {gate_input} from {action} in {_short_job(job)}",
                rationale=(
                    f"With {gate_input} set, anyone who can open an issue or comment can "
                    f"start {action} and put text in front of it. Without it, only users "
                    "with write access can start the agent."
                ),
                edits=[LineEdit(doc.path, line, (text,), ())],
                hop=edge.key,
            )
        )
    return out


def _code_in(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    if edge.discriminator == "unpinned-mcp":
        return _unpinned_mcp(b, edge)
    if edge.discriminator.startswith("fork-pr:"):
        job = _job(b, edge.discriminator.removeprefix("fork-pr:"))
        return _hosted_runner(b, edge, job) if job else []
    job = _job(b, edge.dst[1])
    if job is None:
        return []
    if edge.discriminator.startswith("unpinned:"):
        return _pin_action(b, edge, job, resolve)
    if edge.discriminator == "untrusted-trigger":
        return (
            _pr_target_to_pr(b, edge, job)
            + _checkout_base(b, edge, job)
            + _input_to_env(b, edge, job)
        )
    return []


# ---- GitHub Actions to AWS: OIDC ---------------------------------------------


def _narrow_oidc(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    if b.aws is None:
        return []
    role_arn = edge.dst[1]
    role = b.aws.account.principals.get(role_arn)
    if role is None:
        return []
    # Subjects the business needs: every intended-flow job that assumes this role.
    needed: list[str] = []
    for flow in b.cfg.intended_flows:
        fjob = _job(b, flow.from_)
        if fjob and any(r == role_arn for r, _ in fjob.roles):
            needed.extend(oidc_subjects(fjob))
    needed = sorted(set(needed))
    if not needed:
        return []
    doc = b.aws.account.doc
    edits: list[Edit] = []
    for stmt in role.trust:
        if stmt.effect != "Allow" or not any(k == "Federated" for k, _ in stmt.principals):
            continue
        subs = [v for _, key, vals in stmt.conditions if key.lower() == SUB_KEY for v in vals]
        if subs and all("*" not in s and "?" not in s for s in subs):
            continue  # already exact
        raw = _resolve(doc.data, stmt.evidence.pointer)
        if not isinstance(raw, dict):
            continue
        new = copy.deepcopy(raw)
        conds = new.setdefault("Condition", {})
        for op in list(conds):
            block = {k: v for k, v in conds[op].items() if k.lower() != SUB_KEY}
            if block:
                conds[op] = block
            else:
                del conds[op]
        conds.setdefault("StringEquals", {})[SUB_KEY] = needed[0] if len(needed) == 1 else needed
        edits.append(JsonEdit(doc.path, stmt.evidence.pointer, new))
    if not edits:
        return []
    return [
        Candidate(
            id=f"narrow-oidc-sub:{role.name}",
            template="narrow-oidc-sub",
            title=f"Trust only the exact OIDC subjects intended flows need on {role.name}",
            rationale=(
                f"The trust policy of {role.name} accepts a wildcard subject. Limiting it to "
                f"{', '.join(needed)} keeps every intended job and drops every other one."
            ),
            edits=edits,
            hop=edge.key,
        )
    ]


def _drop_id_token(b: Build, edge: Edge, job: JobInfo) -> list[Candidate]:
    doc = _job_doc(b, job)
    data = doc.data or {}
    job_perms = ((data.get("jobs") or {}).get(job.job_id) or {}).get("permissions")
    if isinstance(job_perms, dict) and "id-token" in job_perms:
        ptr = pointer("jobs", job.job_id, "permissions", "id-token")
    elif isinstance(data.get("permissions"), dict) and "id-token" in data["permissions"]:
        ptr = pointer("permissions", "id-token")
    else:
        return []
    line = doc.line(ptr)
    if line is None:
        return []
    text = _text_lines(b, doc.path)[line - 1]
    if "id-token" not in text:
        return []
    return [
        Candidate(
            id=f"drop-id-token:{_short_job(job)}",
            template="drop-id-token",
            title=f"Stop {_short_job(job)} from requesting an OIDC token",
            rationale=f"Without id-token: write the job cannot assume {edge.dst[1]}.",
            edits=[LineEdit(doc.path, line, (text,), ())],
            hop=edge.key,
        )
    ]


def _oidc(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    if edge.src[0] == "Identity":
        # An outsider presents a token from their own repository (scouts/trust.py): only
        # the trust policy can keep them out.
        return _narrow_oidc(b, edge, None)
    job = _job(b, edge.src[1])
    if job is None:
        return []
    return _narrow_oidc(b, edge, job) + _drop_id_token(b, edge, job)


def _trust_principal(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    """Take an outside AWS account out of a role's trust policy (scouts/trust.py)."""
    if b.aws is None or edge.src[0] != "Identity":
        return []
    account = b.aws.account
    role = account.principals.get(edge.dst[1])
    disc = str(edge.discriminator or "")
    if role is None or not disc.startswith(("account:", "any-account")):
        return []
    outside = disc.removeprefix("account:") if disc.startswith("account:") else None
    own_root = f"arn:aws:iam::{account.account_id}:root"
    doc = account.doc
    edits: list[Edit] = []
    for stmt in role.trust:
        if stmt.effect != "Allow":
            continue
        raw = _resolve(doc.data, stmt.evidence.pointer)
        if not isinstance(raw, dict):
            continue
        principal = raw.get("Principal")
        if outside is None:
            if principal == "*":
                new_principal: Any = {"AWS": own_root}
            elif isinstance(principal, dict) and principal.get("AWS") in ("*", ["*"]):
                new_principal = {**principal, "AWS": own_root}
            else:
                continue
            new = copy.deepcopy(raw)
            new["Principal"] = new_principal
            edits.append(JsonEdit(doc.path, stmt.evidence.pointer, new))
            continue
        if not isinstance(principal, dict) or "AWS" not in principal:
            continue
        values = principal["AWS"] if isinstance(principal["AWS"], list) else [principal["AWS"]]
        keep = [v for v in values if f":{outside}:" not in str(v) and str(v) != outside]
        if len(keep) == len(values):
            continue
        others = {k: v for k, v in principal.items() if k != "AWS"}
        if keep or others:
            new = copy.deepcopy(raw)
            new["Principal"] = {
                **others,
                **({"AWS": keep if len(keep) > 1 else keep[0]} if keep else {}),
            }
            edits.append(JsonEdit(doc.path, stmt.evidence.pointer, new))
        else:
            edits.append(JsonEdit(doc.path, stmt.evidence.pointer, remove=True))
    if not edits:
        return []
    if outside is None:
        title = f"Trust only principals of account {account.account_id} on {role.name}"
        why = (
            f'"Principal": "*" lets any AWS account assume {role.name}. Naming the account '
            "root keeps every principal of this account that its own policies allow."
        )
        cid = f"trust-own-account:{role.name}"
    else:
        title = f"Remove account {outside} from the trust policy of {role.name}"
        why = (
            f"Account {outside} can assume {role.name} whatever this account's policies say. "
            "Every other principal the trust policy names keeps access."
        )
        cid = f"remove-trust-account:{outside}@{role.name}"
    # Several edits to one statement list must apply from the last index up.
    edits.sort(key=lambda e: e.pointer, reverse=True)
    return [
        Candidate(
            id=cid,
            template=cid.split(":", 1)[0],
            title=title,
            rationale=why,
            edits=edits,
            hop=edge.key,
        )
    ]


# ---- AWS IAM --------------------------------------------------------------------


def _statement_index(b: Build) -> dict[str, tuple[Statement, str]]:
    """Evidence pointer -> (statement, owner) for every editable identity statement."""
    account = b.aws.account
    out: dict[str, tuple[Statement, str]] = {}
    for p in account.principals.values():
        for s in p.own_statements:
            out[s.evidence.pointer] = (s, f"{p.type} {p.name}")
    for pol in account.policies.values():
        if pol.arn.startswith(AWS_MANAGED):
            continue
        for s in pol.statements:
            out[s.evidence.pointer] = (s, f"managed policy {pol.name}")
    return out


def _remove_action_edits(b: Build, action: str, pointers: list[str]) -> list[Edit] | None:
    """Edits that drop one action from the given statements, or None if any statement
    grants it only through a wildcard."""
    doc = b.aws.account.doc
    sets: list[Edit] = []
    removes: list[str] = []
    for ptr in pointers:
        raw = _resolve(doc.data, ptr)
        if not isinstance(raw, dict) or "Action" not in raw:
            return None
        acts = raw["Action"] if isinstance(raw["Action"], list) else [raw["Action"]]
        keep = [a for a in acts if a.lower() != action.lower()]
        if any(wildcard_match(a, action, ignore_case=True) for a in keep):
            return None
        if keep:
            new = dict(raw)
            new["Action"] = keep if len(keep) > 1 else keep[0]
            sets.append(JsonEdit(doc.path, ptr, new))
            continue
        # Last action of the statement: remove the statement, or the whole inline
        # policy if this was its only statement.
        stmts_ptr, idx = ptr.rsplit("/", 1)
        siblings = _resolve(doc.data, stmts_ptr)
        if isinstance(siblings, list) and len(siblings) > 1 and idx.isdigit():
            removes.append(ptr)
        elif "/PolicyDocument/" in ptr:
            removes.append(ptr.split("/PolicyDocument/")[0])
        else:
            return None

    def order(p: str) -> list[int | str]:
        return [int(t) if t.isdigit() else t for t in p.split("/")]

    rm = [JsonEdit(doc.path, p, remove=True) for p in sorted(set(removes), key=order, reverse=True)]
    return sets + rm


def _remove_action(
    b: Build, edge: Edge, source: str, actions: list[str], ev_keys: list[str]
) -> list[Candidate]:
    index = _statement_index(b)
    principal = b.aws.account.principals.get(source)
    if principal is None:
        return []
    out = []
    for action in actions:
        stmts = []
        for key in ev_keys:
            ev = b.graph.evidence.get(key)
            if ev is None or ev.file != b.aws.account.doc.path or ev.pointer not in index:
                continue
            stmt, owner = index[ev.pointer]
            if stmt.effect == "Allow" and stmt.matches_action(action):
                stmts.append((ev.pointer, owner))
        if not stmts:
            continue
        edits = _remove_action_edits(b, action, [p for p, _ in stmts])
        if not edits:
            continue
        owners = sorted({o for _, o in stmts})
        shared = [o for o in owners if o.startswith(("group ", "managed policy "))]
        note = f" This also changes {', '.join(shared)} for everyone using it." if shared else ""
        out.append(
            Candidate(
                id=f"remove-action:{action}@{principal.name}",
                template="remove-action",
                title=f"Remove {action} from {', '.join(owners)}",
                rationale=f"{principal.name} keeps every other permission it has.{note}",
                edits=edits,
                hop=edge.key,
            )
        )
    return out


def _detach_admin(b: Build, edge: Edge) -> list[Candidate]:
    account = b.aws.account
    p = account.principals.get(edge.src[1])
    if p is None:
        return []
    doc = account.doc
    raw = _resolve(doc.data, p.pointer)
    removes = []
    for k, att in enumerate(raw.get("AttachedManagedPolicies") or []):
        pol = account.policies.get(att.get("PolicyArn"))
        if pol and any(
            s.effect == "Allow" and "*" in s.actions and "*" in s.resources for s in pol.statements
        ):
            ptr = f"{p.pointer}/AttachedManagedPolicies/{k}"
            removes.append(JsonEdit(doc.path, ptr, remove=True))
    if not removes:
        return []
    return [
        Candidate(
            id=f"detach-admin:{p.name}",
            template="detach-admin",
            title=f"Detach administrator access from {p.type} {p.name}",
            rationale=(
                f"{p.name} holds Allow * on *. Anything that can act as it controls the "
                "account; grant it only what its workload needs."
            ),
            edits=list(reversed(removes)),
            hop=edge.key,
        )
    ]


def _passrole_needs(b: Build, principal_arn: str) -> list[tuple[str, str]]:
    """(role ARN, service or "") pairs that intended flows pass as this principal."""
    out = []
    for flow in b.cfg.intended_flows:
        if flow.action.lower() != "iam:passrole":
            continue
        as_principal = flow.from_ == principal_arn
        if not as_principal:
            fjob = _job(b, flow.from_)
            as_principal = bool(fjob and any(r == principal_arn for r, _ in fjob.roles))
        if as_principal:
            service = next(
                (v for k, v in flow.context.items() if k.lower() == "iam:passedtoservice"), ""
            )
            out.append((flow.resource, service))
    return out


def _scope_passrole(b: Build, edge: Edge, t: Technique) -> list[Candidate]:
    """Replace a broad iam:PassRole grant with one limited to the roles (and services)
    that intended flows pass."""
    account = b.aws.account
    p = account.principals.get(edge.src[1])
    needs = _passrole_needs(b, edge.src[1]) if p else []
    if p is None or not needs:
        return []
    own = {s.evidence.pointer for s in p.own_statements}
    targets = []
    for key in edge.evidence:
        ev = b.graph.evidence.get(key)
        if ev is None or ev.pointer not in own:
            continue
        stmt = next(s for s in p.own_statements if s.evidence.pointer == ev.pointer)
        if stmt.effect == "Allow" and stmt.matches_action("iam:PassRole"):
            targets.append(ev.pointer)
    if len(targets) != 1:
        return []
    doc = account.doc
    ptr = targets[0]
    raw = _resolve(doc.data, ptr)
    stmts_ptr, _ = ptr.rsplit("/", 1)
    siblings = _resolve(doc.data, stmts_ptr)
    if not isinstance(raw, dict) or not isinstance(siblings, list):
        return []
    acts = raw["Action"] if isinstance(raw.get("Action"), list) else [raw.get("Action")]
    keep = [a for a in acts if str(a).lower() != "iam:passrole"]
    if len(keep) == len(acts) or any(
        wildcard_match(a, "iam:PassRole", ignore_case=True) for a in keep
    ):
        return []  # granted through a wildcard; needs a human
    roles = sorted({r for r, _ in needs})
    services = sorted({s for _, s in needs})
    scoped: dict = {
        "Sid": "PassOnlyIntendedRoles",
        "Effect": "Allow",
        "Action": "iam:PassRole",
        "Resource": roles[0] if len(roles) == 1 else roles,
    }
    if all(services):
        scoped["Condition"] = {
            "StringEquals": {"iam:PassedToService": services[0] if len(services) == 1 else services}
        }
    if keep:
        rest = dict(raw)
        rest["Action"] = keep if len(keep) > 1 else keep[0]
        edits: list[Edit] = [
            JsonEdit(doc.path, ptr, rest),
            JsonEdit(doc.path, f"{stmts_ptr}/{len(siblings)}", scoped),
        ]
    else:
        edits = [JsonEdit(doc.path, ptr, scoped)]
    names = ", ".join(r.rsplit("/", 1)[-1] for r in roles)
    to = f" to {', '.join(services)}" if all(services) else ""
    return [
        Candidate(
            id=f"scope-passrole:{p.name}",
            template="scope-passrole",
            title=f"Let {p.name} pass only {names}{to}",
            rationale=(
                f"{t.id} needs iam:PassRole on a role worth stealing. {p.name} keeps "
                f"passing the role its intended flows use and nothing else."
            ),
            edits=edits,
            hop=edge.key,
        )
    ]


def _delete_versions(b: Build, edge: Edge) -> list[Candidate]:
    """Delete the non-default policy versions a SetDefaultPolicyVersion hop would switch to."""
    account = b.aws.account
    out = []
    for key in edge.evidence:
        ev = b.graph.evidence.get(key)
        if ev is None or ev.file != account.doc.path:
            continue
        for policy in account.policies.values():
            version = next(
                (v for v in policy.other_versions if ev.pointer.startswith(v.pointer + "/")),
                None,
            )
            if version is None:
                continue
            out.append(
                Candidate(
                    id=f"delete-policy-version:{policy.name}:{version.version_id}",
                    template="delete-policy-version",
                    title=f"Delete version {version.version_id} of {policy.name}",
                    rationale=(
                        f"{policy.name} {version.version_id} is not in use but still grants "
                        "everything, and whoever can set the default version can bring it "
                        "back. Deleting it keeps the policy as it is today."
                    ),
                    edits=[JsonEdit(account.doc.path, version.pointer, remove=True)],
                    hop=edge.key,
                )
            )
    return out


def _escalate(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    if b.aws is None:
        return []
    technique = edge.props.get("technique")
    if technique == "already-admin":
        return _detach_admin(b, edge)
    t = next((t for t in techniques() if t.id == technique), None)
    if t is None:
        return []
    out = _remove_action(b, edge, edge.src[1], list(t.required), edge.evidence)
    if t.category == "policy-version":
        out = _delete_versions(b, edge) + out
    if any(a.lower() == "iam:passrole" for a in t.required):
        out = _scope_passrole(b, edge, t) + out
    return out


def _remove_policy_principal(b: Build, edge: Edge) -> list[Candidate]:
    """Take one principal out of the resource-policy statements that grant it access."""
    rp = b.aws.resource_policies
    p = b.aws.account.principals.get(edge.src[1])
    if rp.doc is None or p is None:
        return []
    session = f"arn:aws:sts::{b.aws.account.account_id}:assumed-role/{p.name}/"
    out = []
    for key in edge.evidence:
        ev = b.graph.evidence.get(key)
        if ev is None or ev.file != rp.doc.path:
            continue
        try:
            raw = _resolve(rp.doc.data, ev.pointer)
        except (KeyError, IndexError, TypeError, ValueError):
            continue  # the policy is stored as a JSON string; no pointer reaches it
        if not isinstance(raw, dict) or raw.get("Effect") != "Allow":
            continue
        principal = raw.get("Principal")
        if not isinstance(principal, dict) or "AWS" not in principal:
            continue  # Principal "*" names everyone; removing one principal is not possible
        values = principal["AWS"] if isinstance(principal["AWS"], list) else [principal["AWS"]]
        keep = [v for v in values if v != p.arn and not str(v).startswith(session)]
        if len(keep) == len(values):
            continue
        others = {k: v for k, v in principal.items() if k != "AWS"}
        if keep or others:
            new = copy.deepcopy(raw)
            new["Principal"] = {
                **others,
                **({"AWS": keep if len(keep) > 1 else keep[0]} if keep else {}),
            }
            edit: Edit = JsonEdit(rp.doc.path, ev.pointer, new)
        else:
            edit = JsonEdit(rp.doc.path, ev.pointer, remove=True)
        arn = ev.pointer.split("/")[1].replace("~1", "/").replace("~0", "~")
        label = f"{resource_policy_label(arn)}" + (f" (Sid {raw['Sid']})" if raw.get("Sid") else "")
        out.append(
            Candidate(
                id=f"remove-policy-principal:{p.name}@{ev.pointer}",
                template="remove-policy-principal",
                title=f"Remove {p.name} from the {label}",
                rationale=(
                    f"The {label} names {p.name} directly, so it grants access whatever "
                    f"{p.name}'s own policies say. Every other principal it names keeps access."
                ),
                edits=[edit],
                hop=edge.key,
            )
        )
    return out


def _allowed(b: Build, edge: Edge, resolve: ShaResolver | None) -> list[Candidate]:
    if b.aws is None or edge.src[1].startswith("admin:"):
        return []
    action = edge.props.get("action")
    if not action:
        return []
    return _remove_action(b, edge, edge.src[1], [action], edge.evidence) + _remove_policy_principal(
        b, edge
    )


GENERATORS: dict[str, Callable[[Build, Edge, ShaResolver | None], list[Candidate]]] = {
    "CAN_RUN_CODE_IN": _code_in,
    "RUNS_ON": _runs_on,
    "ASSUMES_VIA_OIDC": _oidc,
    "CAN_ASSUME": _trust_principal,
    "CAN_ESCALATE_TO": _escalate,
    "ALLOWED": _allowed,
    "CAN_INSTRUCT": _instruct,
}


def candidates_for(
    b: Build, finding: Finding, resolve: ShaResolver | None = None
) -> list[Candidate]:
    """Candidate fixes for every hop of the finding's best route, in hop order."""
    out: dict[str, Candidate] = {}
    for hop in finding.hops:
        edge = b.graph.edges.get(hop.id)
        gen = GENERATORS.get(edge.type) if edge else None
        if gen is None:
            continue
        for c in gen(b, edge, resolve):
            out.setdefault(c.id, c)
    return list(out.values())
