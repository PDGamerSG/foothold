"""Choose between tested fixes and explain the choice.

Two deciders produce the same Decision:

- `decide_by_rules` needs nothing: it takes the verifier's best tested fix and
  explains it from the verifier's own results.
- `decide_with_claude` asks Claude. Claude reads the scan through Relate's MCP server,
  served from the store with `--read-only` (so it has no write tool), may test up to
  three edits of its own through the same verifier, and returns a structured decision.

Either way, the verifier has the last word: a recommendation must be a fix the
verifier accepted, and every claim must cite IDs that exist in the store (evidence,
edges, findings, flows or fixes). Claims that cite nothing real are dropped.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from foothold.fixes.edits import JsonEdit, LineEdit
from foothold.fixes.templates import Candidate
from foothold.fixes.verify import Analysis, FixPlan, FixResult, analyze, try_candidate
from foothold.store import open_store, query

MODEL = "claude-opus-5-5"
MAX_PROPOSALS = 3
MAX_TURNS = 16


@dataclass
class Claim:
    text: str
    cites: list[str]


@dataclass
class Rejection:
    candidate: str
    reason: str
    cites: list[str]


@dataclass
class Decision:
    finding: str
    recommended: str | None
    summary: str
    claims: list[Claim] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    decided_by: str = "rules"
    dropped_claims: int = 0
    notes: list[str] = field(default_factory=list)
    proposals: list[FixResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        out = asdict(self)
        out["proposals"] = [
            {"id": r.candidate.id, "title": r.candidate.title, "status": r.status}
            for r in self.proposals
        ]
        return out


# ---- citations ------------------------------------------------------------------


def known_ids(store: Path, plan: FixPlan, extra: list[str] = ()) -> set[str]:
    """Every ID a claim may cite."""
    ids: set[str] = set()
    with open_store(store, readonly=True) as db:
        for label in ("Evidence", "Finding", "IntendedFlow", "Technique"):
            ids.update(r["id"] for r in query(db, f"MATCH (n:{label}) RETURN n.key AS id"))
        ids.update(
            r["id"] for r in query(db, "MATCH ()-[r]->() WHERE r.id IS NOT NULL RETURN r.id AS id")
        )
    ids.update(r.candidate.id for r in plan.results)
    if plan.best is not None:
        ids.add(plan.best.candidate.id)
    ids.update(extra)
    return ids


def _clean(decision: Decision, valid: set[str]) -> Decision:
    kept = []
    for claim in decision.claims:
        cites = [c for c in claim.cites if c in valid]
        if cites:
            kept.append(Claim(claim.text, cites))
        else:
            decision.dropped_claims += 1
    decision.claims = kept
    for rej in decision.rejected:
        rej.cites = [c for c in rej.cites if c in valid]
    return decision


# ---- rules ------------------------------------------------------------------------


def _hop_cites(plan: FixPlan, hop_ids: list[str]) -> list[str]:
    cites = []
    for hop in plan.finding.hops:
        if hop.id in hop_ids:
            cites.append(hop.id)
            cites.extend(hop.evidence[:2])
    return cites or hop_ids


def _hop_text(plan: FixPlan, hop_id: str) -> str:
    hop = next((h for h in plan.finding.hops if h.id == hop_id), None)
    if hop is None:
        return "a hop of a later route"
    src = hop.src.get("name") or hop.src["key"]
    dst = hop.dst.get("name") or hop.dst["key"]
    return f"{src} -> {dst} ({hop.type})"


def _why_lower(r: FixResult, best: FixResult) -> str:
    if r.candidate.needs and not best.candidate.needs:
        return "needs a manual input before it can merge"
    if len(r.also_closed) < len(best.also_closed):
        return f"closes fewer other paths ({len(r.also_closed)} against {len(best.also_closed)})"
    if r.lines_changed > best.lines_changed:
        return f"is a larger edit ({r.lines_changed} lines against {best.lines_changed})"
    return "ranks lower on the same checks"


def _rejection(r: FixResult, best: FixResult | None, finding: str) -> Rejection:
    cid = r.candidate.id
    if r.status == "breaks-intended":
        return Rejection(cid, "breaks intended flow " + ", ".join(r.broken_flows), r.broken_flows)
    if r.status == "opens-paths":
        return Rejection(cid, "opens new paths " + ", ".join(r.opened), [cid])
    if r.status == "no-effect":
        return Rejection(cid, "the path still reaches the crown jewel after this edit", [finding])
    if r.status == "partial":
        return Rejection(
            cid,
            f"leaves {r.routes_after} of {r.routes_before} routes open on its own",
            [finding],
        )
    if r.status == "error":
        return Rejection(cid, f"could not be tested: {r.error}", [cid])
    if best is not None:
        return Rejection(cid, f"also closes the path but {_why_lower(r, best)}", [cid])
    return Rejection(cid, r.summary(), [cid])


def decide_by_rules(plan: FixPlan) -> Decision:
    f = plan.finding
    best = plan.best
    if best is None:
        return Decision(
            f.id,
            None,
            "No tested fix closes this path and keeps every intended flow.",
            rejected=[_rejection(r, None, f.id) for r in plan.results],
        )
    steps = plan.steps or [best]
    claims = []
    for n, step in enumerate(steps, 1):
        hop_ids = step.candidate.hop.split(",")
        on_route = any(h.id in hop_ids for h in f.hops)
        prefix = f"Step {n} ({step.candidate.title}) " if len(steps) > 1 else "The edit "
        what = (
            f"cuts {_hop_text(plan, hop_ids[0])}."
            if on_route
            else "cuts the route that is left once the earlier steps are in place."
        )
        claims.append(Claim(prefix + what, _hop_cites(plan, hop_ids)))
    jewel = f.jewel.get("name") or f.jewel["key"]
    foothold = f.foothold.get("name") or f.foothold["key"]
    claims.append(
        Claim(
            f"Scanned again on a copy of the inputs, no route from {foothold} reaches {jewel} "
            f"(was {best.routes_before}), and every intended flow still holds.",
            [f.id, best.candidate.id],
        )
    )
    if best.also_closed:
        claims.append(
            Claim(f"It also closes {', '.join(best.also_closed)}.", list(best.also_closed))
        )
    for need in best.candidate.needs:
        claims.append(Claim(f"Before merging: {need}.", [best.candidate.id]))
    rejected = [_rejection(r, best, f.id) for r in plan.results if r is not best]
    return Decision(f.id, best.candidate.id, best.candidate.title, claims, rejected)


# ---- Claude -----------------------------------------------------------------------

SYSTEM = """\
You review attack-path fixes for Foothold, a tool that joins developer identities, \
GitHub Actions and AWS IAM into one graph stored in Relate (an embedded graph database \
that speaks Cypher).

For one attack path you get the route, and the result of every candidate fix that \
Foothold's verifier tested. The verifier applies each edit to a copy of the input files, \
scans the copy again, and checks two things: whether any route from the foothold still \
reaches the crown jewel, and whether every intended flow (access the business needs) \
still works. Its results are facts; do not second-guess them.

Your job is to pick the fix a security engineer should merge, and explain why in a few \
claims a reviewer can check. Weigh what the results do not capture: whether the edit \
removes the root cause or a symptom, how it changes behaviour for people and jobs that \
are not in the intended flows, and what a reviewer must still do by hand.

You can read the graph with read_cypher and get_schema. Node keys: Identity, \
Credential, Job, Principal (ARN), Resource (ARN), Evidence (ev:...), Finding (F-...), \
IntendedFlow, Fix. Relationships carry an `id`, a `verdict` and an `evidence` list of \
Evidence keys. Look things up when a claim needs it; do not dump the whole graph.

If no tested candidate is good, you may test up to three edits of your own with \
test_json_edit (for aws/authz.json) or test_line_edit (for workflow files). Line numbers \
and JSON pointers refer to the original input files. Read the file content you need \
from the diffs and evidence you are given before proposing.

Your recommendation must be the ID of a fix whose status is "accepted", either a tested \
candidate or one of your own that the verifier accepted. Every claim must cite IDs that \
appear in the material or the graph: evidence keys, relationship ids, finding IDs, \
intended-flow IDs or fix IDs. Claims without a valid citation are discarded. Keep the \
summary to two sentences and use at most five claims.
"""

DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "recommended": {"type": "string"},
        "summary": {"type": "string"},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "cites": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "cites"],
                "additionalProperties": False,
            },
        },
        "rejected": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "candidate": {"type": "string"},
                    "reason": {"type": "string"},
                    "cites": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["candidate", "reason", "cites"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["recommended", "summary", "claims", "rejected"],
    "additionalProperties": False,
}

LOCAL_TOOLS: list[dict[str, Any]] = [
    {
        "name": "test_json_edit",
        "description": (
            "Test one edit of a JSON input file (normally aws/authz.json) with Foothold's "
            "verifier. Sets the value at a JSON pointer, or removes it. Returns the "
            "verifier's status, effect and the diff. At most three proposals in total."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "One line naming the change."},
                "rationale": {"type": "string"},
                "file": {"type": "string", "description": "Path inside the input folder."},
                "pointer": {"type": "string", "description": "JSON pointer, e.g. /A/0/B"},
                "value_json": {
                    "type": "string",
                    "description": "New value as JSON text. Ignored when remove is true.",
                },
                "remove": {"type": "boolean"},
            },
            "required": ["title", "rationale", "file", "pointer", "value_json", "remove"],
            "additionalProperties": False,
        },
    },
    {
        "name": "test_line_edit",
        "description": (
            "Test one edit of a text input file (a workflow YAML) with Foothold's verifier. "
            "Replaces lines start .. start+len(old_lines)-1 (1-based); old_lines must match "
            "the file exactly. Returns the verifier's status, effect and the diff. At most "
            "three proposals in total."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "rationale": {"type": "string"},
                "file": {"type": "string"},
                "start": {"type": "integer"},
                "old_lines": {"type": "array", "items": {"type": "string"}},
                "new_lines": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "rationale", "file", "start", "old_lines", "new_lines"],
            "additionalProperties": False,
        },
    },
]


def _brief(plan: FixPlan, flows: list[dict]) -> str:
    f = plan.finding
    lines = [
        f"Finding {f.id}: {f.foothold.get('name') or f.foothold['key']} reaches "
        f"{f.jewel.get('name') or f.jewel['key']} ({f.alternatives + 1} route(s)).",
        "",
        "Best route, hop by hop (relationship id, type, from -> to, evidence keys):",
    ]
    for i, h in enumerate(f.hops, 1):
        tech = f" [{h.technique}: {h.technique_name}]" if h.technique else ""
        lines.append(
            f"{i}. {h.id} {h.type} {h.src['key']} -> {h.dst['key']}{tech} "
            f"evidence={','.join(h.evidence)}"
        )
    lines += ["", "Intended flows:"]
    lines += [f"- {fl['id']}: {fl.get('description') or ''} ({fl.get('verdict')})" for fl in flows]
    lines += ["", "Tested candidates (verifier results):"]
    results = list(plan.results)
    if plan.best is not None and plan.best not in results:
        results.insert(0, plan.best)
    for r in results:
        c = r.candidate
        lines.append(
            f"\n### {c.id}\nstatus: {r.status}\ntitle: {c.title}\neffect: {r.summary()}\n"
            f"rationale: {c.rationale}\nlines changed: {r.lines_changed}\n"
            f"manual inputs: {'; '.join(c.needs) or 'none'}\n"
            f"diff:\n{r.diff or '(none)'}"
        )
    best = plan.best.candidate.id if plan.best else "none"
    lines += ["", f"The verifier's own ranking puts {best} first."]
    return "\n".join(lines)


def _edit_from(name: str, args: dict) -> JsonEdit | LineEdit:
    if name == "test_json_edit":
        value = None if args["remove"] else json.loads(args["value_json"])
        return JsonEdit(args["file"], args["pointer"], value, bool(args["remove"]))
    return LineEdit(
        args["file"], int(args["start"]), tuple(args["old_lines"]), tuple(args["new_lines"])
    )


def _schema_of(tool) -> dict:
    """MCP tool input schema; the attribute name differs between mcp releases."""
    schema = getattr(tool, "input_schema", None)
    return schema if schema is not None else tool.inputSchema


def _block_text(content) -> str:
    parts = []
    for item in getattr(content, "content", None) or []:
        text = getattr(item, "text", None)
        parts.append(text if text is not None else str(item))
    return "\n".join(parts)


async def decide_with_claude(
    plan: FixPlan,
    root: Path,
    store: Path,
    *,
    client: Any = None,
    model: str = MODEL,
    effort: str = "high",
    relate_command: str | None = "relate",
) -> Decision:
    """Ask Claude to choose. Falls back to the rules decision if Claude does not return a
    usable answer. `client` is an `anthropic.AsyncAnthropic` (created if None)."""
    from contextlib import AsyncExitStack

    if client is None:
        import anthropic

        client = anthropic.AsyncAnthropic()

    rules = decide_by_rules(plan)
    with open_store(store, readonly=True) as db:
        flows = query(
            db,
            "MATCH (f:IntendedFlow) RETURN f.key AS id, f.description AS description, "
            "f.verdict AS verdict ORDER BY id",
        )

    async with AsyncExitStack() as stack:
        mcp_session = None
        tools: list[dict[str, Any]] = list(LOCAL_TOOLS)
        if relate_command and shutil.which(relate_command):
            from mcp import ClientSession
            from mcp.client.stdio import StdioServerParameters, stdio_client

            params = StdioServerParameters(
                command=relate_command,
                args=["serve", "--database", str(store), "--read-only", "--mcp", "stdio"],
            )
            read, write = await stack.enter_async_context(stdio_client(params))
            mcp_session = await stack.enter_async_context(ClientSession(read, write))
            await mcp_session.initialize()
            listed = await mcp_session.list_tools()
            tools = [
                {"name": t.name, "description": t.description or "", "input_schema": _schema_of(t)}
                for t in listed.tools
            ] + tools

        work = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="foothold-agent-")))
        baseline: Analysis | None = None
        proposals: list[FixResult] = []
        messages: list[dict[str, Any]] = [{"role": "user", "content": _brief(plan, flows)}]
        final = None

        for _ in range(MAX_TURNS):
            response = await client.beta.messages.create(
                model=model,
                max_tokens=16000,
                system=SYSTEM,
                tools=tools,
                messages=messages,
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": DECISION_SCHEMA},
                },
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            if response.stop_reason == "refusal":
                rules.notes.append("Claude declined to answer; kept the rules decision")
                return rules
            if response.stop_reason in ("end_turn", "max_tokens"):
                final = response
                break
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if block.name in ("test_json_edit", "test_line_edit"):
                    if len(proposals) >= MAX_PROPOSALS:
                        text, is_error = f"Limit reached: {MAX_PROPOSALS} proposals.", True
                    else:
                        if baseline is None:
                            baseline = analyze(root.resolve(), work / "baseline.rl")
                        text, is_error = _propose(
                            block.name, block.input, plan, baseline, work, proposals
                        )
                elif mcp_session is not None:
                    result = await mcp_session.call_tool(block.name, block.input)
                    text = _block_text(result)[:20000]
                    is_error = bool(getattr(result, "is_error", getattr(result, "isError", False)))
                else:
                    text, is_error = f"Unknown tool {block.name}", True
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": text,
                        **({"is_error": True} if is_error else {}),
                    }
                )
            messages.append({"role": "user", "content": results})

    if final is None:
        rules.notes.append("Claude did not finish within the turn limit; kept the rules decision")
        return rules
    text = next((b.text for b in final.content if b.type == "text"), "")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        rules.notes.append("Claude's answer was not valid JSON; kept the rules decision")
        return rules

    decision = Decision(
        plan.finding.id,
        raw.get("recommended"),
        raw.get("summary", ""),
        [Claim(c["text"], list(c["cites"])) for c in raw.get("claims", [])],
        [Rejection(r["candidate"], r["reason"], list(r["cites"])) for r in raw.get("rejected", [])],
        decided_by=getattr(final, "model", model) or model,
        proposals=proposals,
    )
    accepted = {r.candidate.id for r in plan.results if r.status == "accepted"}
    if plan.best is not None:
        accepted.add(plan.best.candidate.id)
    accepted.update(p.candidate.id for p in proposals if p.status == "accepted")
    if decision.recommended not in accepted:
        decision.notes.append(
            f"Claude recommended {decision.recommended!r}, which the verifier did not "
            f"accept; using the verifier's best tested fix instead"
        )
        decision.recommended = rules.recommended
    valid = known_ids(store, plan, [p.candidate.id for p in proposals])
    return _clean(decision, valid)


def _propose(name, args, plan, baseline, work, proposals) -> tuple[str, bool]:
    try:
        edit = _edit_from(name, args)
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        return f"Could not build the edit: {exc}", True
    cand = Candidate(
        id=f"proposal-{len(proposals) + 1}",
        template="proposal",
        title=str(args.get("title", "")),
        rationale=str(args.get("rationale", "")),
        edits=[edit],
    )
    result = try_candidate(baseline, plan.finding.id, cand, work, baseline)
    proposals.append(result)
    body = {
        "id": cand.id,
        "status": result.status,
        "effect": result.summary(),
        "lines_changed": result.lines_changed,
        "diff": result.diff,
    }
    return json.dumps(body, indent=2), result.status == "error"


# ---- store -------------------------------------------------------------------------


def record_decision(store: Path, decision: Decision) -> None:
    with open_store(store) as db:
        db.execute(
            "MATCH (f:Finding {key: $id}) SET f.decision_json = $json, f.decided_by = $by",
            {
                "id": decision.finding,
                "json": json.dumps(decision.to_dict()),
                "by": decision.decided_by,
            },
        )
        db.execute("MATCH (x:Fix {finding: $id}) SET x.chosen = false", {"id": decision.finding})
        if decision.recommended:
            db.execute(
                "MATCH (x:Fix {key: $key}) SET x.chosen = true",
                {"key": f"{decision.finding}/{decision.recommended}"},
            )
