"""Guardrails as graph queries: `foothold check`.

A policy is one read-only Cypher statement over a scan store whose rows are violations. A
policy passes when its statement returns no rows. Foothold ships a built-in set, and a team
adds its own in `foothold.yml` (`policies:`) or in a separate YAML file, so a rule such as
"no pull request job may reach a production role" is written once as a graph question and
checked on every scan, in CI, or by a coding agent over MCP.

Each statement returns at least a `subject` column. Optional columns: `target`, `detail`,
`finding` (a Finding key) and `evidence` (an Evidence key, resolved to file and line).
Statements follow the same rules as the named queries: bounded, ACYCLIC variable-length
patterns and no `CALL { }`, so they also run on the hosted read-only store.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from foothold import schema
from foothold.store import query

A = "|".join(schema.ATTACK_RELATIONSHIPS)
SEVERITIES = ("high", "medium", "low")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
# Outside footholds: anyone on GitHub, and the maintainers and publishers of third-party code.
OUTSIDER = (
    "(s.kind IN ['external', 'third-party'] OR s.key = 'github:anyone' "
    "OR s.key STARTS WITH 'maintainer:' OR s.key STARTS WITH 'publisher:')"
)
NOT_ACCEPTED = "NOT EXISTS { MATCH (:Exception {state: 'active'})-[:ACCEPTS]->(f) }"


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Policy:
    id: str
    title: str
    severity: str
    why: str
    cypher: str
    needs: str = ""  # a label the store must hold for the policy to apply, e.g. Finding
    refs: tuple[str, ...] = ()  # OWASP and other references
    source: str = "built-in"


@dataclass
class Result:
    policy: Policy
    status: str  # pass, fail, not-applicable, error
    violations: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""

    def as_dict(self) -> dict:
        p = self.policy
        return {
            "id": p.id,
            "title": p.title,
            "severity": p.severity,
            "why": p.why,
            "refs": list(p.refs),
            "source": p.source,
            "cypher": p.cypher,
            "status": self.status,
            "violations": self.violations,
            "error": self.error,
        }


BUILT_IN: tuple[Policy, ...] = (
    Policy(
        "outsider-reaches-data",
        "No outside foothold has a route to a crown jewel",
        "high",
        "Anyone on GitHub, or the maintainer of third-party code a job runs, needs no "
        "credential of yours to start; a route from them is the shortest way in.",
        "MATCH (f:Finding {verdict: 'reachable'})-[:STARTS_AT]->(s:Identity) "
        f"WHERE {OUTSIDER} AND {NOT_ACCEPTED} "
        "MATCH (f)-[:REACHES]->(t) "
        "RETURN f.key AS finding, s.name AS subject, coalesce(t.name, t.key) AS target, "
        "f.hop_count AS hops ORDER BY finding",
        needs="Finding",
        refs=("OWASP CICD-SEC-4 Poisoned Pipeline Execution",),
    ),
    Policy(
        "outsider-code-in-cloud-job",
        "No job that outsiders can run code in assumes a cloud role",
        "high",
        "A job that runs code from a fork, an issue or an unpinned action must not also hold "
        "a cloud identity; split it into a job that builds and a job that deploys.",
        f"MATCH (s:Identity)-[r:CAN_RUN_CODE_IN]->(j:Job)-[o:ASSUMES_VIA_OIDC]->(p) "
        f"WHERE {OUTSIDER} AND r.verdict <> 'unreachable' "
        "RETURN s.name AS subject, coalesce(j.name, j.key) AS job, j.key AS target, "
        "coalesce(p.name, p.key) AS detail, head(r.evidence) AS evidence "
        "ORDER BY target, subject",
        refs=(
            "OWASP CICD-SEC-4 Poisoned Pipeline Execution",
            "OWASP CICD-SEC-5 Insufficient PBAC",
        ),
    ),
    Policy(
        "third-party-code-unpinned",
        "No third-party code runs by a tag or version its maintainer can move",
        "medium",
        "A tag can be pointed at new code at any time; a commit SHA or an exact package "
        "version cannot.",
        "MATCH (s:Identity)-[r:CAN_RUN_CODE_IN]->(j) "
        "WHERE (s.kind = 'third-party' OR s.key STARTS WITH 'maintainer:' "
        "OR s.key STARTS WITH 'publisher:') AND r.verdict <> 'unreachable' "
        "RETURN s.name AS subject, coalesce(j.name, j.key) AS target, "
        "head(r.evidence) AS evidence ORDER BY subject, target",
        refs=("OWASP CICD-SEC-3 Dependency Chain Abuse",),
    ),
    Policy(
        "laptop-becomes-admin",
        "No developer laptop can become account administrator",
        "medium",
        "A stolen laptop credential should reach what its owner works on, not the whole "
        "account through an escalation.",
        "MATCH (s:Identity {kind: 'developer'}) "
        f"MATCH p = ACYCLIC (s)-[:{A}]->{{1,8}}(t:Principal {{type: 'admin'}}) "
        "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
        "RETURN s.name AS subject, t.name AS target, min(length(p)) AS hops "
        "ORDER BY subject",
        needs="Principal",
        refs=("OWASP CICD-SEC-2 Inadequate Identity and Access Management",),
    ),
    Policy(
        "agent-on-route",
        "No AI agent sits on a route to a crown jewel",
        "high",
        "Text an agent reads can steer it; an agent on a route turns a comment or an issue "
        "into a step towards production data.",
        "MATCH (f:Finding)-[:STEP]->(a:Agent) WHERE f.verdict <> 'unreachable' "
        "MATCH (f)-[:REACHES]->(t) "
        "RETURN f.key AS finding, a.name AS subject, coalesce(t.name, t.key) AS target, "
        "f.verdict AS detail ORDER BY finding",
        needs="Finding",
        refs=("OWASP LLM01:2025 Prompt Injection",),
    ),
    Policy(
        "agent-lethal-trifecta",
        "No AI agent reads text anyone can write, holds a credential and can send data out",
        "high",
        "With all three on one agent, injected text can make it copy private data to where "
        "outsiders read it, with no further access; remove one of the three.",
        "MATCH (a:Agent)-[:CONNECTS_TO]->(r:McpServer {reads_untrusted: true}) "
        "MATCH (a)-[:CONNECTS_TO]->(o:McpServer {sends_out: true}) "
        "MATCH (a)-[:CONNECTS_TO]->(:McpServer)-[:HOLDS]->(c:Credential) "
        "WITH a, collect(DISTINCT r.name) AS reads, collect(DISTINCT o.name) AS sends, "
        "collect(DISTINCT coalesce(c.name, c.key)) AS holds "
        "RETURN a.name AS subject, holds[0] AS target, "
        "'reads ' + reads[0] + '; sends out through ' + sends[0] AS detail ORDER BY subject",
        needs="McpServer",
        refs=(
            "OWASP LLM01:2025 Prompt Injection",
            "OWASP LLM02:2025 Sensitive Information Disclosure",
        ),
    ),
    Policy(
        "route-without-tested-fix",
        "Every open route has a tested fix that keeps every intended flow",
        "medium",
        "A route with no fix that passed the rescan needs a design change or an accepted "
        "risk with an expiry date.",
        "MATCH (f:Finding {verdict: 'reachable'}) "
        f"WHERE {NOT_ACCEPTED} "
        "AND NOT EXISTS { MATCH (:Fix {status: 'accepted'})-[:CLOSES]->(f) } "
        "MATCH (f)-[:STARTS_AT]->(s) MATCH (f)-[:REACHES]->(t) "
        "RETURN f.key AS finding, coalesce(s.name, s.key) AS subject, "
        "coalesce(t.name, t.key) AS target ORDER BY finding",
        needs="Fix",
    ),
    Policy(
        "intended-flow-broken",
        "Every intended flow works in the scanned configuration",
        "high",
        "foothold.yml lists what must keep working; a flow that does not work now means the "
        "configuration or the declaration is wrong.",
        "MATCH (i:IntendedFlow) WHERE i.verdict <> 'reachable' "
        "RETURN i.key AS subject, i.resource AS target, i.verdict AS detail, "
        "i.evidence AS evidence ORDER BY subject",
        needs="IntendedFlow",
    ),
    Policy(
        "accepted-risk-lapsed",
        "No accepted risk is past its date or covers a changed route",
        "high",
        "An exception covers one route until one date; after either changes it needs a new review.",
        "MATCH (e:Exception) WHERE e.state <> 'active' "
        "RETURN e.finding AS subject, e.expires AS target, e.state AS detail, "
        "e.evidence AS evidence ORDER BY subject",
        needs="Exception",
    ),
    Policy(
        "undecided-route",
        "No route depends on a hop Foothold could not decide",
        "low",
        "An unknown hop needs a fact the input does not hold, such as a role's trust policy "
        "or a repository setting; add it and scan again.",
        "MATCH (f:Finding {verdict: 'unknown'}) WHERE NOT f.model_dependent "
        "MATCH (f)-[:STARTS_AT]->(s) MATCH (f)-[:REACHES]->(t) "
        "RETURN f.key AS finding, coalesce(s.name, s.key) AS subject, "
        "coalesce(t.name, t.key) AS target ORDER BY finding",
        needs="Finding",
    ),
)

WRITE_WORDS = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV|CALL)\b", re.IGNORECASE
)


def _from_entry(entry: Any, source: str) -> Policy:
    if not isinstance(entry, dict):
        raise PolicyError(f"{source}: a policy is a mapping with id, title and cypher")
    pid = str(entry.get("id") or "")
    if not ID_RE.match(pid):
        raise PolicyError(f"{source}: id {pid!r} must be lower-case letters, digits and dashes")
    cypher = str(entry.get("cypher") or "").strip()
    if not cypher:
        raise PolicyError(f"{source}: policy {pid} has no cypher")
    # The store is opened read-only, so a write would fail anyway; refuse it up front with a
    # clear message. CALL is refused because Relate's read-only MCP tool refuses it too.
    word = WRITE_WORDS.search(re.sub(r"'[^']*'|\"[^\"]*\"", "''", cypher))
    if word:
        raise PolicyError(f"{source}: policy {pid} uses {word.group(1).upper()}; read only")
    severity = str(entry.get("severity") or "medium").lower()
    if severity not in SEVERITIES:
        raise PolicyError(f"{source}: policy {pid} severity must be one of {SEVERITIES}")
    return Policy(
        id=pid,
        title=str(entry.get("title") or pid),
        severity=severity,
        why=str(entry.get("why") or ""),
        cypher=cypher,
        needs=str(entry.get("needs") or ""),
        refs=tuple(str(r) for r in entry.get("refs") or ()),
        source=source,
    )


def load_file(path: str | Path) -> list[Policy]:
    """Policies from a YAML file: a top-level `policies:` list (foothold.yml works as is)."""
    path = Path(path)
    if path.is_dir():
        path = path / "foothold.yml"
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise PolicyError(f"{path}: {exc}") from None
    entries = data.get("policies") if isinstance(data, dict) else data
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise PolicyError(f"{path}: policies must be a list")
    out = [_from_entry(e, f"{path.name}#{i}") for i, e in enumerate(entries)]
    ids = [p.id for p in out]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise PolicyError(f"{path}: duplicate policy ids {', '.join(dupes)}")
    return out


def select(
    extra: list[Policy], only: list[str] | None = None, built_in: bool = True
) -> list[Policy]:
    """Built-in policies (unless turned off) followed by extra ones; an extra policy with a
    built-in id replaces it. only keeps the named ids."""
    by_id: dict[str, Policy] = {p.id: p for p in BUILT_IN} if built_in else {}
    for p in extra:
        by_id[p.id] = p
    out = list(by_id.values())
    if only:
        missing = sorted(set(only) - set(by_id))
        if missing:
            raise PolicyError(f"no policy named {', '.join(missing)}")
        out = [p for p in out if p.id in only]
    return out


def _labels(db) -> set[str]:
    rows = query(db, "MATCH (n) RETURN DISTINCT labels(n)[0] AS label")
    return {r["label"] for r in rows}


def _resolve_evidence(db, rows: list[dict]) -> None:
    keys = sorted({r["evidence"] for r in rows if isinstance(r.get("evidence"), str)})
    if not keys:
        return
    found = {
        e["key"]: e
        for e in query(
            db,
            "MATCH (e:Evidence) WHERE e.key IN $keys "
            "RETURN e.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt",
            {"keys": keys},
        )
    }
    for r in rows:
        ev = found.get(r.get("evidence"))
        r["evidence"] = (
            {"file": ev["file"], "line": ev["line"], "excerpt": ev["excerpt"]} if ev else None
        )


def run(db, policies: list[Policy]) -> list[Result]:
    labels = _labels(db)
    out = []
    for p in policies:
        if p.needs and p.needs not in labels:
            out.append(Result(p, "not-applicable"))
            continue
        try:
            rows = query(db, p.cypher)
        except Exception as exc:  # a user policy with bad Cypher must not stop the others
            out.append(Result(p, "error", error=str(exc).splitlines()[0][:300]))
            continue
        if rows and "subject" not in rows[0]:
            out.append(Result(p, "error", error="the statement returns no `subject` column"))
            continue
        _resolve_evidence(db, rows)
        out.append(Result(p, "fail" if rows else "pass", rows))
    return out


def failing(results: list[Result], fail_on: str) -> list[Result]:
    """Results that should fail the check: failed policies at or above fail_on, and errors."""
    if fail_on == "never":
        return [r for r in results if r.status == "error"]
    limit = SEVERITIES.index(fail_on)
    return [
        r
        for r in results
        if r.status == "error"
        or (r.status == "fail" and SEVERITIES.index(r.policy.severity) <= limit)
    ]


def summary(results: list[Result]) -> dict:
    return {
        s: sum(r.status == s for r in results) for s in ("pass", "fail", "not-applicable", "error")
    }


def _row_text(row: dict) -> str:
    parts = [str(row.get("subject"))]
    if row.get("target") is not None:
        parts.append(f"-> {row['target']}")
    if row.get("detail"):
        parts.append(f"({row['detail']})")
    if row.get("finding"):
        parts.insert(0, f"{row['finding']}:")
    ev = row.get("evidence")
    if isinstance(ev, dict):
        parts.append(f"[{ev['file']}:{ev['line']}]")
    return " ".join(parts)


def text(results: list[Result], limit: int = 5) -> str:
    lines = []
    width = max((len(r.policy.id) for r in results), default=10)
    for r in results:
        count = f"{len(r.violations)} violation(s)" if r.status == "fail" else ""
        head = f"{r.status.upper():<14} {r.policy.severity:<6} {r.policy.id:<{width}}"
        lines.append(f"{head}  {r.policy.title}  {count}".rstrip())
        if r.status == "error":
            lines.append(f"    {r.error}")
        for row in r.violations[:limit]:
            lines.append("    " + _row_text(row))
        if len(r.violations) > limit:
            lines.append(f"    ... {len(r.violations) - limit} more")
    s = summary(results)
    lines.append(
        f"{len(results)} policies: {s['pass']} pass, {s['fail']} fail, "
        f"{s['not-applicable']} not applicable, {s['error']} error"
    )
    return "\n".join(lines)


def markdown(results: list[Result], limit: int = 10) -> str:
    s = summary(results)
    out = [
        "### Foothold policies",
        "",
        f"**{s['fail']} failing**, {s['pass']} passing, {s['not-applicable']} not applicable"
        + (f", {s['error']} with errors" if s["error"] else "")
        + ".",
        "",
        "| | Policy | Severity | Violations |",
        "|---|---|---|---|",
    ]
    mark = {"pass": "pass", "fail": "**fail**", "not-applicable": "n/a", "error": "**error**"}
    for r in results:
        n = len(r.violations) if r.status == "fail" else ""
        out.append(
            f"| {mark[r.status]} | `{r.policy.id}` {r.policy.title} | {r.policy.severity} | {n} |"
        )
    for r in results:
        if r.status != "fail":
            continue
        out += [
            "",
            f"<details><summary><code>{r.policy.id}</code>: {len(r.violations)}</summary>",
            "",
        ]
        out += [f"- {_row_text(row)}" for row in r.violations[:limit]]
        if len(r.violations) > limit:
            out.append(f"- ... {len(r.violations) - limit} more")
        out += ["", "```cypher", r.policy.cypher, "```", "", "</details>"]
    return "\n".join(out) + "\n"


def sarif(results: list[Result], uri_base: str = "") -> dict:
    from foothold import __version__

    level = {"high": "error", "medium": "warning", "low": "note"}
    rules = [
        {
            "id": f"policy/{r.policy.id}",
            "name": r.policy.id,
            "shortDescription": {"text": r.policy.title},
            "fullDescription": {"text": r.policy.why or r.policy.title},
            "defaultConfiguration": {"level": level[r.policy.severity]},
            "properties": {"tags": ["security", *r.policy.refs]},
        }
        for r in results
    ]
    out = []
    for r in results:
        if r.status != "fail":
            continue
        for row in r.violations:
            res: dict[str, Any] = {
                "ruleId": f"policy/{r.policy.id}",
                "level": level[r.policy.severity],
                "message": {"text": f"{r.policy.title}: {_row_text(row)}"},
            }
            ev = row.get("evidence")
            if isinstance(ev, dict) and ev.get("file"):
                region = {"startLine": int(ev["line"])} if ev.get("line") else {}
                res["locations"] = [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri_base + ev["file"]},
                            **({"region": region} if region else {}),
                        }
                    }
                ]
            out.append(res)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "foothold-policies",
                        "version": __version__,
                        "informationUri": "https://github.com/PDGamerSG/foothold",
                        "rules": rules,
                    }
                },
                "results": out,
            }
        ],
    }
