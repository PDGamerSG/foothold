"""One remediation plan for every path: tested patches picked greedily, proven together.

`fix --all` tests fixes one finding at a time. A plan picks a small set of those tested
patches from the (:Fix)-[:CLOSES]->(:Finding) relationships with a greedy cover, then
applies all of them to one copy of the inputs and scans again. Only that combined scan
decides what the plan closes; the per-finding results are only used to choose.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import relate

from foothold.diff import diff_findings
from foothold.fixes.edits import EditError, apply_edits, unified_diff
from foothold.fixes.templates import Candidate, ShaResolver, candidates_for
from foothold.fixes.verify import analyze
from foothold.store import query

_ACCEPTED = (
    "MATCH (x:Fix {status: 'accepted'})-[:CLOSES]->(f:Finding) "
    "RETURN x.candidate AS candidate, collect(DISTINCT f.key) AS closes, "
    "min(x.lines_changed) AS lines, min(size(x.needs)) AS needs_count, "
    "collect(x.needs) AS needs"
)


def choose_with_needs(db: relate.Database) -> tuple[list[str], dict[str, list[str]]]:
    """Candidate ids in plan order, and the manual inputs each one needs.

    Greedy cover: repeatedly take the patch that closes the most findings not yet
    covered; ties go to fewer changed lines, then to the id. Patches with no manual
    inputs are used first; patches that need one only cover what is left.
    """
    rows = query(db, _ACCEPTED)
    needs = {
        r["candidate"]: sorted({n for group in r["needs"] for n in group or []})
        for r in rows
        if r["needs_count"]
    }
    covered: set[str] = set()
    steps: list[str] = []
    for manual in (False, True):
        pool = [r for r in rows if bool(r["needs_count"]) == manual]
        while True:
            best = min(
                pool,
                key=lambda r: (-len(set(r["closes"]) - covered), r["lines"], r["candidate"]),
                default=None,
            )
            if best is None or not set(best["closes"]) - covered:
                break
            steps.append(best["candidate"])
            covered |= set(best["closes"])
    return steps, {s: needs[s] for s in steps if s in needs}


def closes_of(db: relate.Database) -> dict[str, list[str]]:
    """Findings each accepted patch closed when it was tested on its own."""
    return {r["candidate"]: sorted(r["closes"]) for r in query(db, _ACCEPTED)}


def choose(db: relate.Database) -> list[str]:
    return choose_with_needs(db)[0]


@dataclass
class PlanResult:
    steps: list[str]
    closed: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)  # expected to close, still open
    uncovered: list[str] = field(default_factory=list)  # no chosen patch was meant to close
    broken_flows: list[str] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # chosen, but could not be applied
    needs: dict[str, list[str]] = field(default_factory=dict)
    titles: dict[str, str] = field(default_factory=dict)
    step_patches: dict[str, str] = field(default_factory=dict)  # in order, each on the last
    patch: str = ""
    total: int = 0

    @property
    def verified(self) -> bool:
        return not (self.remaining or self.broken_flows or self.opened or self.dropped)

    @property
    def pending(self) -> list[str]:
        """Chosen steps that still need manual input (a pinned SHA, say) before applying."""
        return [s for s in self.steps if self.needs.get(s)]

    @property
    def ready(self) -> bool:
        """Verified, and every step can be applied as written."""
        return self.verified and not self.pending

    def to_dict(self) -> dict:
        return {
            "steps": [
                {"candidate": s, "title": self.titles.get(s, ""), "needs": self.needs.get(s, [])}
                for s in self.steps
            ],
            "closed": self.closed,
            "remaining": self.remaining,
            "uncovered": self.uncovered,
            "broken_flows": self.broken_flows,
            "opened": self.opened,
            "dropped": self.dropped,
            "findings": self.total,
            "verified": self.verified,
            "ready": self.ready,
            "pending": self.pending,
            "patch": self.patch,
        }


def _known_candidates(analysis, resolve: ShaResolver | None) -> dict[str, Candidate]:
    known: dict[str, Candidate] = {}
    for f in analysis.findings:
        for c in candidates_for(analysis.build, f, resolve):
            known.setdefault(c.id, c)
    return known


def _parts(cid: str, known: dict[str, Candidate]) -> list[Candidate] | None:
    """The candidates behind an id; a combined fix is its steps, in order."""
    if cid in known:
        return [known[cid]]
    if not cid.startswith("combined:"):
        return None
    parts = cid.removeprefix("combined:").split("+")
    if all(p in known for p in parts):
        return [known[p] for p in parts]
    return None


def verify(
    root: str | Path,
    candidates: list[str],
    resolve: ShaResolver | None = None,
    expect: list[str] | None = None,
) -> PlanResult:
    """Apply every chosen candidate to one copy of the inputs and scan it once.

    Candidates are generated again from the inputs by the same templates `fix` uses.
    A candidate that cannot be regenerated, or whose edits no longer apply after the
    earlier ones, is dropped and reported; nothing is guessed. expect names the
    findings the plan is meant to close (all of them when None): one of those still
    open is `remaining`, any other open finding is `uncovered`.
    """
    root = Path(root).resolve()
    result = PlanResult(list(candidates))
    with tempfile.TemporaryDirectory(prefix="foothold-plan-") as tmp:
        work = Path(tmp)
        original = analyze(root, work / "baseline.rl")
        result.total = len(original.findings)
        known = _known_candidates(original, resolve)
        inputs = work / "input"
        shutil.copytree(root, inputs)
        first: dict[str, str] = {}
        for cid in candidates:
            parts = _parts(cid, known)
            if parts is None:
                result.dropped.append(cid)
                continue
            snapshot = work / "before-step"
            shutil.rmtree(snapshot, ignore_errors=True)
            shutil.copytree(inputs, snapshot)
            try:
                changes = apply_edits(inputs, [e for c in parts for e in c.edits])
            except (EditError, OSError, ValueError, KeyError):
                shutil.rmtree(inputs)
                shutil.copytree(snapshot, inputs)
                result.dropped.append(cid)
                continue
            for c in parts:
                if c.needs:
                    result.needs.setdefault(cid, []).extend(c.needs)
            result.titles[cid] = " + ".join(c.title for c in parts)
            result.step_patches[cid] = unified_diff(changes)
            for file, (before, _after) in changes.items():
                first.setdefault(file, before)
        after = analyze(inputs, work / "plan.rl")
        result.patch = unified_diff(
            {f: (text, (inputs / f).read_text()) for f, text in sorted(first.items())}
        )
        changes = diff_findings(
            original.findings, after.findings, original.flow_verdicts(), after.flow_verdicts()
        )
        result.closed = sorted(c.id for c in changes.closed)
        result.opened = sorted(
            {c.id for c in changes.opened}
            | {c.id for c in changes.regressions if c.kind == "changed"}
        )
        result.broken_flows = sorted(c.id for c in changes.broken_flows)
        still = {f.id for f in after.findings}
        open_ = sorted(f.id for f in original.findings if f.id in still)
        meant = set(expect) if expect is not None else set(open_)
        result.remaining = [f for f in open_ if f in meant]
        result.uncovered = [f for f in open_ if f not in meant]
    result.steps = [s for s in candidates if s not in result.dropped]
    return result


def record(db: relate.Database, result: PlanResult) -> None:
    """Write (:Plan {key: 'plan'})-[:INCLUDES {order}]->(:Fix) and -[:CLOSES]->(:Finding)."""
    db.execute("MATCH (p:Plan) DETACH DELETE p")
    db.execute(
        "CREATE (p:Plan {key: 'plan'}) SET p += $props",
        {
            "props": {
                "steps": result.steps,
                "closed": result.closed,
                "remaining": result.remaining,
                "uncovered": result.uncovered,
                "broken_flows": result.broken_flows,
                "opened": result.opened,
                "dropped": result.dropped,
                "verified": result.verified,
                "patch": result.patch,
                "lines_changed": sum(
                    1
                    for line in result.patch.splitlines()
                    if line[:1] in "+-" and not line.startswith(("+++", "---"))
                ),
            }
        },
    )
    for order, cid in enumerate(result.steps, 1):
        db.execute(
            "MATCH (p:Plan {key: 'plan'}) "
            "MATCH (x:Fix {candidate: $c, status: 'accepted'}) "
            "WITH p, x ORDER BY COUNT { (x)-[:CLOSES]->() } DESC, x.key LIMIT 1 "
            "MERGE (p)-[:INCLUDES {order: $order}]->(x)",
            {"c": cid, "order": order},
        )
    db.execute(
        "MATCH (p:Plan {key: 'plan'}) UNWIND $ids AS id MATCH (f:Finding {key: id}) "
        "MERGE (p)-[:CLOSES]->(f)",
        {"ids": result.closed},
    )
