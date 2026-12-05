"""Test candidate fixes by applying them to a copy of the inputs and scanning again.

Nothing here edits a graph by hand. Every candidate is a set of file edits, and its
result comes from the same scouts and the same Relate path query as a normal scan.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from foothold.diff import diff_findings
from foothold.fixes.edits import EditError, apply_edits, changed_lines, unified_diff
from foothold.fixes.templates import Candidate, ShaResolver, candidates_for
from foothold.flows import FlowResult
from foothold.paths import Finding
from foothold.scan import Build, run_scan

# Order in which results are listed: usable fixes first.
STATUS_ORDER = ("accepted", "breaks-intended", "opens-paths", "partial", "no-effect", "error")


@dataclass
class Analysis:
    root: Path
    findings: list[Finding]
    flows: list[FlowResult]
    build: Build

    def finding(self, fid: str) -> Finding | None:
        return next((f for f in self.findings if f.id == fid), None)

    def routes(self, fid: str) -> int:
        f = self.finding(fid)
        return 0 if f is None else f.alternatives + 1

    def flow_verdicts(self) -> dict[str, str]:
        return {f.id: f.verdict for f in self.flows}


def analyze(root: Path, store: Path) -> Analysis:
    result = run_scan(root, store)
    return Analysis(Path(root), result.findings, result.flows, result.build)


@dataclass
class FixResult:
    candidate: Candidate
    status: str
    routes_before: int
    routes_after: int
    broken_flows: list[str] = field(default_factory=list)
    also_closed: list[str] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    diff: str = ""
    lines_changed: int = 0
    next_route: str = ""
    error: str = ""
    strengthened: list[str] = field(default_factory=list)

    @property
    def closes(self) -> bool:
        return self.routes_after == 0 and not self.error

    @property
    def keeps_intended(self) -> bool:
        return not self.broken_flows

    def summary(self) -> str:
        if self.status == "error":
            return f"could not be tested: {self.error}"
        parts = []
        if self.closes:
            parts.append("closes the path")
        elif self.routes_after < self.routes_before:
            parts.append(f"cuts routes {self.routes_before} -> {self.routes_after}")
        else:
            parts.append("does not close the path")
        if self.broken_flows:
            parts.append("breaks " + ", ".join(self.broken_flows))
        if self.opened:
            parts.append("opens " + ", ".join(self.opened))
        if self.strengthened:
            parts.append("strengthens " + ", ".join(self.strengthened))
        if self.also_closed:
            parts.append("also closes " + ", ".join(self.also_closed))
        return "; ".join(parts)


def _status(r: FixResult) -> str:
    if r.error:
        return "error"
    if r.broken_flows:
        return "breaks-intended"
    if r.opened or r.strengthened:
        return "opens-paths"
    if r.closes:
        return "accepted"
    if r.routes_after < r.routes_before:
        return "partial"
    return "no-effect"


def rank_key(r: FixResult) -> tuple:
    return (
        STATUS_ORDER.index(r.status),
        r.routes_after,
        bool(r.candidate.needs),
        -len(r.also_closed),
        r.lines_changed,
        r.candidate.id,
    )


def try_candidate(
    base: Analysis, target: str, candidate: Candidate, workdir: Path, original: Analysis
) -> FixResult:
    """Apply candidate to a copy of base.root and compare the new scan with base.

    Intended flows are compared with the original inputs, so a fix built on earlier
    steps cannot hide a flow that an earlier step already broke.
    """
    copy = Path(tempfile.mkdtemp(prefix="try-", dir=workdir))
    inputs = copy / "input"
    shutil.copytree(base.root, inputs)
    result = FixResult(candidate, "error", base.routes(target), base.routes(target))
    try:
        changes = apply_edits(inputs, candidate.edits)
        after = analyze(inputs, copy / "scan.rl")
    except (EditError, OSError, ValueError, KeyError) as exc:
        result.error = str(exc)
        return result
    result.diff = unified_diff(changes)
    result.lines_changed = changed_lines(result.diff)
    result.routes_after = after.routes(target)
    remaining = after.finding(target)
    if remaining is not None:
        result.next_route = remaining.signature
    changes = diff_findings(
        original.findings, after.findings, original.flow_verdicts(), after.flow_verdicts()
    )
    result.also_closed = [change.id for change in changes.closed if change.id != target]
    result.opened = [change.id for change in changes.opened]
    result.strengthened = [change.id for change in changes.regressions if change.kind == "changed"]
    result.broken_flows = [change.id for change in changes.broken_flows]
    result.status = _status(result)
    return result


@dataclass
class FixPlan:
    finding: Finding
    results: list[FixResult]
    best: FixResult | None = None
    steps: list[FixResult] = field(default_factory=list)  # set when best is combined

    @property
    def combined(self) -> bool:
        return bool(self.steps)

    def to_dict(self) -> dict:
        def one(r: FixResult) -> dict:
            c = r.candidate
            return {
                "id": c.id,
                "template": c.template,
                "title": c.title,
                "rationale": c.rationale,
                "status": r.status,
                "summary": r.summary(),
                "closes": r.closes,
                "keeps_intended": r.keeps_intended,
                "routes_before": r.routes_before,
                "routes_after": r.routes_after,
                "broken_flows": r.broken_flows,
                "also_closed": r.also_closed,
                "opened": r.opened,
                "strengthened": r.strengthened,
                "needs": c.needs,
                "lines_changed": r.lines_changed,
                "diff": r.diff,
                "error": r.error,
            }

        return {
            "finding": self.finding.id,
            "foothold": self.finding.foothold["key"],
            "jewel": self.finding.jewel["key"],
            "routes": self.finding.alternatives + 1,
            "best": one(self.best) if self.best else None,
            "combined_from": [s.candidate.id for s in self.steps],
            "results": [one(r) for r in self.results],
        }


def _combine(steps: list[FixResult]) -> Candidate:
    cands = [s.candidate for s in steps]
    return Candidate(
        id="combined:" + "+".join(c.id for c in cands),
        template="combined",
        title=" + ".join(c.title for c in cands),
        rationale=" ".join(c.rationale for c in cands),
        edits=[e for c in cands for e in c.edits],
        hop=",".join(c.hop for c in cands),
        needs=[n for c in cands for n in c.needs],
    )


def plan_fixes(
    root: str | Path,
    finding_ids: list[str] | None = None,
    *,
    resolve: ShaResolver | None = None,
    max_steps: int = 3,
    workdir: str | Path | None = None,
) -> list[FixPlan]:
    """Test every candidate for each finding (all findings if finding_ids is None) and
    pick the best tested fix for each.

    If no single edit closes a finding (because several routes reach the same crown
    jewel), take the edit that cuts the most routes without breaking anything, then
    generate candidates for the route that is left, up to max_steps times.
    """
    with tempfile.TemporaryDirectory(prefix="foothold-fix-") as tmp:
        work = Path(workdir) if workdir else Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        original = analyze(Path(root).resolve(), work / "baseline.rl")
        ids = [f.id for f in original.findings] if finding_ids is None else finding_ids
        plans = []
        for fid in ids:
            finding = original.finding(fid)
            if finding is None:
                raise KeyError(fid)
            plans.append(_plan(original, finding, resolve, max_steps, work))
        return plans


def plan_fix(root: str | Path, finding_id: str, **kwargs) -> FixPlan:
    return plan_fixes(root, [finding_id], **kwargs)[0]


def _plan(
    original: Analysis,
    finding: Finding,
    resolve: ShaResolver | None,
    max_steps: int,
    work: Path,
) -> FixPlan:
    results = [
        try_candidate(original, finding.id, c, work, original)
        for c in candidates_for(original.build, finding, resolve)
    ]
    results.sort(key=rank_key)
    plan = FixPlan(finding, results)
    if results and results[0].status == "accepted":
        plan.best = results[0]
        return plan

    current, pool, steps = original, results, []
    for _ in range(max_steps):
        progress = [r for r in pool if r.status == "partial"]
        if not progress:
            return plan
        pick = min(progress, key=rank_key)
        steps.append(pick)
        step_dir = Path(tempfile.mkdtemp(prefix="step-", dir=work))
        shutil.copytree(current.root, step_dir / "input")
        apply_edits(step_dir / "input", pick.candidate.edits)
        current = analyze(step_dir / "input", step_dir / "scan.rl")
        remaining = current.finding(finding.id)
        if remaining is None:
            break
        pool = [
            try_candidate(current, finding.id, c, work, original)
            for c in candidates_for(current.build, remaining, resolve)
        ]
        accepted = sorted((r for r in pool if r.status == "accepted"), key=rank_key)
        if accepted:
            steps.append(accepted[0])
            break
    else:
        return plan

    combined = try_candidate(original, finding.id, _combine(steps), work, original)
    if combined.status == "accepted":
        plan.best = combined
        plan.steps = steps
    return plan
