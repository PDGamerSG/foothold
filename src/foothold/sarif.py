"""SARIF 2.1.0 output, so attack paths show up in GitHub code scanning.

One result per finding. The primary location is the hop the best tested fix
changes, when there is one, because that is the line a reviewer should look at;
otherwise the first hop with a source line. The whole route is a code flow with
one step per hop, so code scanning can walk it.
"""

from __future__ import annotations

import hashlib

from foothold import __version__
from foothold.paths import Finding, Hop
from foothold.vocab import SARIF_VERB, attack_ids_for, verb

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
INFO_URI = "https://github.com/PDGamerSG/foothold"

RULES = {
    "reachable": {
        "id": "FH001",
        "name": "AttackPathToCrownJewel",
        "short": "A foothold can reach a crown-jewel resource",
        "level": "error",
        "severity": "9.0",
    },
    "unknown": {
        "id": "FH002",
        "name": "PossibleAttackPathToCrownJewel",
        "short": "A foothold may reach a crown-jewel resource; some hop could not be decided",
        "level": "warning",
        "severity": "6.0",
    },
    "model_dependent": {
        "id": "FH003",
        "name": "AgentInstructedPathToCrownJewel",
        "short": "Path that depends on an AI agent following injected text",
        "level": "warning",
        "severity": "6.0",
    },
}


def _rule_key(f: Finding) -> str:
    return "model_dependent" if f.model_dependent else f.verdict


HELP = (
    "Foothold joins developer identities, GitHub Actions workflows and AWS IAM into one "
    "graph and reports every route from a foothold (a laptop, an outside contributor, the "
    "maintainer of an unpinned action) to a crown-jewel resource. Each step of the route "
    "cites the file and line it comes from. Run `foothold why <store> <finding>` for the "
    "evidence and `foothold fix <input> <finding>` for tested fixes."
)


def _rule(verdict: str) -> dict:
    r = RULES[verdict]
    return {
        "id": r["id"],
        "name": r["name"],
        "shortDescription": {"text": r["short"]},
        "fullDescription": {"text": HELP},
        "help": {"text": HELP, "markdown": HELP},
        "helpUri": INFO_URI,
        "defaultConfiguration": {"level": r["level"]},
        "properties": {
            "security-severity": r["severity"],
            "tags": ["security", "attack-path"],
            "precision": "high" if verdict == "reachable" else "medium",
        },
    }


def _location(ev: dict, uri_base: str, text: str | None = None) -> dict:
    region = {"startLine": int(ev["line"])} if ev.get("line") else {"startLine": 1}
    loc: dict = {
        "physicalLocation": {
            "artifactLocation": {"uri": uri_base + ev["file"]},
            "region": region,
        }
    }
    if text:
        loc["message"] = {"text": text}
    return loc


def _name(node: dict) -> str:
    if node.get("label") == "Job":
        return node["key"].replace(".github/workflows/", "")
    return str(node.get("name") or node["key"])


def _step(hop: Hop) -> str:
    what = verb(SARIF_VERB, hop.type)
    text = f"{_name(hop.src)} {what} {_name(hop.dst)}"
    if hop.technique:
        text += f" ({hop.technique})"
    if hop.detail and hop.type != "ALLOWED":
        text += f": {hop.detail}"
    elif hop.type == "ALLOWED" and hop.detail:
        text += f" ({hop.detail})"
    return text


def _first_evidence(hop: Hop, evidence: dict[str, dict]) -> dict | None:
    items = [evidence[k] for k in hop.evidence if k in evidence]
    with_line = [e for e in items if e.get("line")]
    return (with_line or items or [None])[0]


def _primary(f: Finding, evidence: dict[str, dict], fix: dict | None) -> dict | None:
    hops = f.hops
    if fix and fix.get("hop"):
        targets = set(str(fix["hop"]).split(","))
        hops = [h for h in f.hops if h.id in targets] + f.hops
    for hop in hops:
        ev = _first_evidence(hop, evidence)
        if ev is not None:
            return ev
    return None


def _message(f: Finding, fix: dict | None) -> tuple[str, str]:
    route = " -> ".join([_name(f.hops[0].src)] + [_name(h.dst) for h in f.hops])
    others = f" ({f.alternatives} other routes)" if f.alternatives else ""
    text = (
        f"{_name(f.foothold)} can reach {_name(f.jewel)} in {len(f.hops)} hops "
        f"across {', '.join(f.layers)}{others}: {route}."
    )
    md = (
        f"**{_name(f.foothold)}** can reach **{_name(f.jewel)}** in {len(f.hops)} hops "
        f"across {', '.join(f.layers)}{others}.\n\n"
        + "\n".join(f"{i}. {_step(h)}" for i, h in enumerate(f.hops, 1))
    )
    if fix:
        state = "keeps every intended flow" if not fix.get("broken_flows") else "breaks flows"
        text += f" Best tested fix: {fix['title']} ({fix['status']}, {state})."
        md += (
            f"\n\n**Best tested fix** ({fix['status']}, {state}): {fix['title']}. "
            f"Run `foothold fix <input> {f.id} --patch fix.patch` for the patch."
        )
    return text, md


def to_sarif(
    findings: list[Finding],
    evidence: dict[str, dict],
    fixes: dict[str, dict] | None = None,
    uri_base: str = "",
    exceptions: dict[str, dict] | None = None,
) -> dict:
    """SARIF log for these findings. uri_base is prepended to every input-relative
    path, so the URIs are relative to the repository root code scanning expects."""
    fixes = fixes or {}
    if uri_base and not uri_base.endswith("/"):
        uri_base += "/"
    verdicts = sorted({_rule_key(f) for f in findings if f.verdict in RULES}, key=list(RULES).index)
    rules = [_rule(v) for v in verdicts]
    index = {r["id"]: i for i, r in enumerate(rules)}
    results = []
    for f in findings:
        if f.verdict not in RULES:
            continue
        rule = RULES[_rule_key(f)]
        fix = fixes.get(f.id)
        primary = _primary(f, evidence, fix)
        text, md = _message(f, fix)
        steps = []
        for hop in f.hops:
            ev = _first_evidence(hop, evidence)
            if ev is not None:
                steps.append({"location": _location(ev, uri_base, _step(hop))})
        result: dict = {
            "ruleId": rule["id"],
            "ruleIndex": index[rule["id"]],
            "level": rule["level"],
            "message": {"text": text, "markdown": md},
            "locations": [_location(primary, uri_base)]
            if primary
            else [_location({"file": "foothold.yml"}, uri_base)],
            "partialFingerprints": {
                "footholdRoute/v1": hashlib.sha256(f.signature.encode()).hexdigest()[:32]
            },
            "properties": {
                "tags": [
                    "security",
                    "attack-path",
                    *sorted({f"mitre-attack/{t}" for h in f.hops for t in attack_ids_for(h)}),
                ],
                "finding": f.id,
                "foothold": f.foothold["key"],
                "crownJewel": f.jewel["key"],
                "layers": f.layers,
                "hops": len(f.hops),
                "otherRoutes": f.alternatives,
            },
        }
        if steps:
            result["codeFlows"] = [{"threadFlows": [{"locations": steps}]}]
        exc = (exceptions or {}).get(f.id)
        if exc and exc.get("state") == "active":
            # An accepted risk from foothold.yml: code scanning shows it as dismissed.
            result["suppressions"] = [
                {
                    "kind": "external",
                    "status": "accepted",
                    "justification": f"{exc['reason']} Approved by {exc['approved_by']} "
                    f"until {exc['expires']}.",
                }
            ]
        if fix:
            result["properties"]["bestFix"] = {
                "candidate": fix.get("candidate"),
                "title": fix["title"],
                "status": fix["status"],
                "linesChanged": fix.get("lines_changed"),
            }
        results.append(result)
    return {
        "$schema": SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Foothold",
                        "version": __version__,
                        "semanticVersion": __version__,
                        "informationUri": INFO_URI,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
