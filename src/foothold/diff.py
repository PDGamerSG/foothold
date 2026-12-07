"""Compare two scans: which attack paths a change opens, closes or reroutes, and which
intended flows it breaks."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from typing import TYPE_CHECKING

from foothold.paths import Finding
from foothold.vocab import VIEW_VERB, verb

if TYPE_CHECKING:
    from foothold.fixes.verify import FixPlan

_RANK = {"reachable": 0, "unknown": 1, "unreachable": 2}
SCOPE_UNAVAILABLE = "Scan scope cannot be compared. Re-scan both inputs to record their scope."


@dataclass
class FindingChange:
    kind: str  # opened, closed or changed
    id: str
    base: Finding | None
    head: Finding | None
    reasons: list[str] = field(default_factory=list)

    @property
    def finding(self) -> Finding:
        f = self.head or self.base
        assert f is not None
        return f

    @property
    def worse(self) -> bool:
        """True if the change gives an attacker more than before."""
        if self.kind == "opened":
            return True
        if self.kind == "changed" and self.base and self.head:
            return _RANK[self.head.verdict] < _RANK[self.base.verdict]
        return False


@dataclass
class FlowChange:
    id: str
    base: str | None
    head: str | None

    @property
    def broken(self) -> bool:
        return self.base == "reachable" and self.head != "reachable"


@dataclass
class ScanDiff:
    opened: list[FindingChange] = field(default_factory=list)
    closed: list[FindingChange] = field(default_factory=list)
    changed: list[FindingChange] = field(default_factory=list)
    unchanged: int = 0
    flows: list[FlowChange] = field(default_factory=list)
    scope_comparable: bool | None = None
    scope_lost: list[str] = field(default_factory=list)

    @property
    def regressions(self) -> list[FindingChange]:
        return [c for c in self.opened + self.changed if c.worse]

    @property
    def broken_flows(self) -> list[FlowChange]:
        return [f for f in self.flows if f.broken]

    @property
    def empty(self) -> bool:
        return not (self.opened or self.closed or self.changed or self.flows)


def diff_findings(
    base: list[Finding],
    head: list[Finding],
    base_flows: dict[str, str] | None = None,
    head_flows: dict[str, str] | None = None,
) -> ScanDiff:
    """Findings are matched by ID, which is derived from (foothold, crown jewel)."""
    b = {f.id: f for f in base}
    h = {f.id: f for f in head}
    out = ScanDiff()
    for fid in sorted(h.keys() - b.keys()):
        out.opened.append(FindingChange("opened", fid, None, h[fid]))
    for fid in sorted(b.keys() - h.keys()):
        out.closed.append(FindingChange("closed", fid, b[fid], None))
    for fid in sorted(b.keys() & h.keys()):
        old, new = b[fid], h[fid]
        reasons = []
        if old.verdict != new.verdict:
            reasons.append(f"verdict {old.verdict} -> {new.verdict}")
        if old.signature != new.signature:
            reasons.append("best route changed")
        if old.alternatives != new.alternatives:
            reasons.append(f"routes {old.alternatives + 1} -> {new.alternatives + 1}")
        if reasons:
            out.changed.append(FindingChange("changed", fid, old, new, reasons))
        else:
            out.unchanged += 1
    base_flows, head_flows = base_flows or {}, head_flows or {}
    for fid in sorted(base_flows.keys() | head_flows.keys()):
        if base_flows.get(fid) != head_flows.get(fid):
            out.flows.append(FlowChange(fid, base_flows.get(fid), head_flows.get(fid)))
    return out


def _route(f: Finding) -> str:
    names = [f.hops[0].src.get("name") or f.hops[0].src["key"]]
    names += [h.dst.get("name") or h.dst["key"] for h in f.hops]
    return " → ".join(str(n) for n in names)


MAX_DIAGRAMS = 5


def _mermaid_label(text: str) -> str:
    """Text that cannot close the quotes, brackets or edge label it sits in."""
    out = str(text).replace('"', "'").replace("]", ")").replace("[", "(").replace("|", "/")
    return " ".join(out.replace("`", "").splitlines())


def _node_name(node: dict) -> str:
    if node.get("label") == "Job":
        return node["key"].replace(".github/workflows/", "")
    return str(node.get("name") or node["key"])


def mermaid(f: Finding) -> str:
    """One finding's route as a left-to-right Mermaid flowchart."""
    nodes = [f.hops[0].src] + [h.dst for h in f.hops]
    lines = ["flowchart LR"]
    lines += [f'  n{i}["{_mermaid_label(_node_name(n))}"]' for i, n in enumerate(nodes)]
    for i, h in enumerate(f.hops):
        label = verb(VIEW_VERB, h.type) + ("" if h.verdict == "reachable" else f" ({h.verdict})")
        arrow = "-->" if h.verdict == "reachable" else "-.->"
        lines.append(f"  n{i} {arrow}|{_mermaid_label(label)}| n{i + 1}")
    return "\n".join(lines)


def _fix_block(fid: str, plan: FixPlan | None, shown: dict[str, str]) -> list[str]:
    if plan is None:
        return []
    best = plan.best
    if best is not None and best.diff in shown:
        return [
            f"Tested fix: {escape(best.candidate.title)} ({best.status}), the same patch as "
            f"for `{shown[best.diff]}`.",
            "",
        ]
    if best is not None:
        shown[best.diff] = fid
        also = (
            f" Also closes {', '.join(f'`{x}`' for x in best.also_closed)}."
            if best.also_closed
            else ""
        )
        needs = "".join(f"\n\nBefore applying: {escape(n)}" for n in best.candidate.needs)
        return [
            "<details><summary>Tested fix: "
            + escape(best.candidate.title)
            + f" ({best.status}, keeps every intended flow)</summary>",
            "",
            f"Applied to a copy of this pull request's inputs and scanned again: it closes "
            f"`{fid}`.{also}{needs}",
            "",
            "```diff",
            best.diff.rstrip("\n"),
            "```",
            "",
            "</details>",
            "",
        ]
    tried = [f"- {escape(r.candidate.title)}: {escape(r.summary())}" for r in plan.results]
    return [
        "<details><summary>No tested fix closes this path and keeps every intended flow</summary>",
        "",
        *(tried or ["- no candidate edit applies to this route"]),
        "",
        "</details>",
        "",
    ]


def _diagrams(d: ScanDiff, fixes: dict[str, FixPlan] | None) -> list[str]:
    opened = list(d.opened)
    if not opened:
        return []
    lines = ["**Opened paths**", ""]
    shown: dict[str, str] = {}
    for c in opened[:MAX_DIAGRAMS]:
        f = c.finding
        lines += [
            f"`{c.id}` {escape(_node_name(f.foothold))} reaches {escape(_node_name(f.jewel))} "
            f"({f.verdict})",
            "",
            "```mermaid",
            mermaid(f),
            "```",
            "",
        ]
        if fixes is not None:
            lines += _fix_block(c.id, fixes.get(c.id), shown)
    if len(opened) > MAX_DIAGRAMS:
        lines += [f"and {len(opened) - MAX_DIAGRAMS} more.", ""]
    return lines


def to_markdown(d: ScanDiff, fixes: dict[str, FixPlan] | None = None) -> str:
    """A pull-request comment body. fixes: tested fix plans for opened findings."""
    lines = ["### Foothold: attack path changes", ""]
    if d.scope_comparable is False:
        lines += [SCOPE_UNAVAILABLE, ""]
    if d.scope_lost:
        lines += ["**Scan scope lost**", ""]
        lines.extend(
            f"- <code>{escape(' '.join(entry.splitlines()))}</code>" for entry in d.scope_lost
        )
        lines.append("")
    if d.empty:
        lines.append("No attack path or intended flow changed.")
        return "\n".join(lines) + "\n"
    summary = (
        f"**{len(d.opened)} opened**, **{len(d.closed)} closed**, "
        f"{len(d.changed)} changed, {d.unchanged} unchanged."
    )
    lines += [summary, ""]
    if d.opened or d.closed or d.changed:
        lines += [
            "| | ID | Foothold | Crown jewel | Verdict | Route |",
            "|---|---|---|---|---|---|",
        ]
        for c in d.opened + d.changed + d.closed:
            f = c.finding
            mark = {"opened": "**opened**", "closed": "closed", "changed": "changed"}[c.kind]
            verdict = f.verdict if c.kind != "closed" else "closed"
            extra = f" ({'; '.join(c.reasons)})" if c.reasons else ""
            lines.append(
                f"| {mark} | `{c.id}` | {f.foothold.get('name') or f.foothold['key']} | "
                f"{f.jewel.get('name') or f.jewel['key']} | {verdict}{extra} | {_route(f)} |"
            )
        lines.append("")
    if d.flows:
        lines += ["**Intended flows**", ""]
        for fc in d.flows:
            mark = "**broken**" if fc.broken else "changed"
            lines.append(f"- `{fc.id}`: {fc.base or 'absent'} → {fc.head or 'absent'} ({mark})")
        lines.append("")
    lines += _diagrams(d, fixes)
    return "\n".join(lines)
