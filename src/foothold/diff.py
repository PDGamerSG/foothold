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
    def new_routes(self) -> int:
        """Routes the head side has that the base side did not, or has with a stronger
        verdict. When either side has no route list (findings loaded without routes), a
        rise in the route count stands in for it."""
        if self.kind != "changed" or not (self.base and self.head):
            return 0
        old, new = self.base.routes, self.head.routes
        if not old or not new:
            return max(0, self.head.alternatives - self.base.alternatives)
        return sum(
            1 for key, verdict in new.items() if key not in old or _RANK[verdict] < _RANK[old[key]]
        )

    @property
    def worse(self) -> bool:
        """True if the change gives an attacker more than before: a new finding, a stronger
        verdict, or a route the base side did not have, even when the count is the same."""
        if self.kind == "opened":
            return True
        if self.kind == "changed" and self.base and self.head:
            return _RANK[self.head.verdict] < _RANK[self.base.verdict] or self.new_routes > 0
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
class Accepted:
    """An exception as one side of a diff sees it."""

    finding: str
    reason: str
    approved_by: str
    expires: str
    state: str  # active or expired, on that side's scan date


@dataclass
class ScanDiff:
    opened: list[FindingChange] = field(default_factory=list)
    closed: list[FindingChange] = field(default_factory=list)
    changed: list[FindingChange] = field(default_factory=list)
    unchanged: int = 0
    flows: list[FlowChange] = field(default_factory=list)
    scope_comparable: bool | None = None
    scope_lost: list[str] = field(default_factory=list)
    # Exceptions (accepted risk), judged by judge_exceptions.
    accepted: dict[str, Accepted] = field(default_factory=dict)  # active, route unchanged
    expired_exceptions: list[Accepted] = field(default_factory=list)
    rerouted_exceptions: list[Accepted] = field(default_factory=list)
    unused_exceptions: list[Accepted] = field(default_factory=list)
    exceptions_changed: list[str] = field(default_factory=list)
    # Exceptions this change adds or edits: they take effect once on the base side.
    pending_exceptions: list[Accepted] = field(default_factory=list)
    # Declarations (crown jewels, intended flows, identities), set by declarations.judge.
    declarations: list[str] = field(default_factory=list)
    closed_by_declaration: dict[str, str] = field(default_factory=dict)
    declaration_failures: list[str] = field(default_factory=list)
    # Opened paths that a history store saw closed before (set from `diff --history`).
    reopened: list[dict] = field(default_factory=list)

    @property
    def regressions(self) -> list[FindingChange]:
        return [c for c in self.opened + self.changed if c.worse and c.id not in self.accepted]

    @property
    def exception_failures(self) -> list[Accepted]:
        return self.expired_exceptions + self.rerouted_exceptions

    @property
    def broken_flows(self) -> list[FlowChange]:
        return [f for f in self.flows if f.broken]

    @property
    def empty(self) -> bool:
        return not (self.opened or self.closed or self.changed or self.flows)

    @property
    def failures(self) -> bool:
        """Whether `--fail-on-new` fails this change."""
        return bool(
            self.regressions
            or self.broken_flows
            or self.exception_failures
            or self.declaration_failures
        )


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
        change = FindingChange("changed", fid, old, new, reasons)
        if change.new_routes and old.routes and new.routes:
            reasons.append(f"{change.new_routes} new route(s)")
        if reasons:
            out.changed.append(change)
        else:
            out.unchanged += 1
    base_flows, head_flows = base_flows or {}, head_flows or {}
    for fid in sorted(base_flows.keys() | head_flows.keys()):
        if base_flows.get(fid) != head_flows.get(fid):
            out.flows.append(FlowChange(fid, base_flows.get(fid), head_flows.get(fid)))
    return out


def judge_exceptions(
    d: ScanDiff,
    base: list[Finding],
    head: list[Finding],
    base_exceptions: dict[str, Accepted],
    head_exceptions: dict[str, Accepted],
) -> ScanDiff:
    """Apply exceptions to a diff. A change cannot accept its own risk.

    Only an exception on both sides counts, on the base side's terms: one the change
    adds or edits is pending (listed for the reviewer) and takes effect once it is on
    the base side, and one the change removes no longer accepts anything. An active
    exception accepts its finding, so a change to it does not fail the check. It keeps
    accepting the finding only while the route is the one it was approved for: when the
    best route changed, the exception no longer applies. An expired exception fails. An
    exception whose finding is not in the head scan is unused.
    """
    b = {f.id: f for f in base}
    h = {f.id: f for f in head}
    for fid, new in sorted(head_exceptions.items()):
        e = base_exceptions.get(fid)
        if e is None or _terms(e) != _terms(new):
            d.pending_exceptions.append(new)
        if e is None:
            continue
        if fid not in h:
            d.unused_exceptions.append(e)
        elif e.state != "active":
            d.expired_exceptions.append(e)
        elif fid in b and b[fid].signature != h[fid].signature:
            d.rerouted_exceptions.append(e)
        else:
            d.accepted[fid] = e
    for fid in sorted(base_exceptions.keys() | head_exceptions.keys()):
        old, new = base_exceptions.get(fid), head_exceptions.get(fid)
        same = (
            old is not None
            and new is not None
            and (
                (old.reason, old.approved_by, old.expires)
                == (new.reason, new.approved_by, new.expires)
            )
        )
        if same:
            continue
        if old is None:
            d.exceptions_changed.append(f"{fid}: added, until {new.expires}")
        elif new is None:
            d.exceptions_changed.append(f"{fid}: removed")
        else:
            d.exceptions_changed.append(f"{fid}: changed, now until {new.expires}")
    return d


def _terms(e: Accepted) -> tuple[str, str, str]:
    return (e.reason, e.approved_by, e.expires)


def _memory_lines(d: ScanDiff) -> list[str]:
    """Reopened paths and declaration changes."""
    lines: list[str] = []
    if d.reopened:
        lines += ["**Paths this change reopens**", ""]
        for r in d.reopened:
            n = r["reopened_before"]
            before = f"; reopened {n} time(s) before" if n else ""
            lines.append(
                f"- `{r['id']}` ({escape(r['foothold'])} → {escape(r['jewel'])}) was closed in "
                f"`{escape(r['closed_in'])}` ({r['closed_at']}), first seen in "
                f"`{escape(r['first_seen'])}`{before}"
            )
        lines.append("")
    if d.declaration_failures:
        lines += ["**Declarations narrowed in the same change as configuration**", ""]
        lines += [f"- {escape(x)}" for x in d.declaration_failures]
        lines += [
            "",
            "Removing what Foothold protects hides routes without changing access, so it "
            "cannot share a change with configuration. Land it on its own.",
            "",
        ]
    if d.closed_by_declaration:
        lines += ["**Closed by a declaration, not by a fix**", ""]
        lines += [
            f"- `{fid}`: {escape(why)}; access may be unchanged"
            for fid, why in sorted(d.closed_by_declaration.items())
        ]
        lines.append("")
    if d.declarations:
        lines += ["**Declarations changed by this change**", ""]
        lines += [f"- {escape(x)}" for x in d.declarations]
        lines.append("")
    return lines


def _exception_lines(d: ScanDiff) -> list[str]:
    lines: list[str] = _memory_lines(d)
    changed_ids = {c.id for c in d.opened + d.changed}
    excused = [e for fid, e in sorted(d.accepted.items()) if fid in changed_ids]
    if excused:
        lines += ["**Accepted risk**", ""]
        lines += [
            f"- `{e.finding}` accepted until {e.expires} ({escape(e.reason)}), approved by "
            f"{escape(e.approved_by)}"
            for e in excused
        ]
        lines.append("")
    problems = [
        f"- exception for {e.finding} expired on {e.expires} ({escape(e.reason)}); "
        "review it again or remove it"
        for e in d.expired_exceptions
    ] + [
        f"- `{e.finding}`: the route changed since the exception was approved; review it again"
        for e in d.rerouted_exceptions
    ]
    if problems:
        lines += ["**Exceptions that no longer apply**", "", *problems, ""]
    if d.unused_exceptions:
        lines += ["**Unused exceptions**", ""]
        lines += [
            f"- unused exception for {e.finding} (no such finding in this scan)"
            for e in d.unused_exceptions
        ]
        lines.append("")
    if d.exceptions_changed:
        lines += ["**Exceptions added or changed by this change**", ""]
        lines += [f"- {escape(x)}" for x in d.exceptions_changed]
        lines.append("")
        if d.pending_exceptions:
            lines += [
                "An exception takes effect once it is on the base branch; this check "
                "judges the paths it names without it.",
                "",
            ]
    return lines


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
        extra = _exception_lines(d)
        if extra:
            lines += ["", *extra]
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
            if c.id in d.accepted and c.kind != "closed":
                verdict += ", accepted"
            if c.id in d.closed_by_declaration and c.kind == "closed":
                verdict += " by a declaration"
            if c.kind == "opened" and any(r["id"] == c.id for r in d.reopened):
                verdict += ", reopened"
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
    lines += _exception_lines(d)
    lines += _diagrams(d, fixes)
    return "\n".join(lines)


def accepted_from_config(cfg) -> dict[str, Accepted]:
    """Exceptions declared in a foothold.yml, judged on its scan date."""
    today = cfg.today
    return {
        e.finding: Accepted(
            e.finding, e.reason, e.approved_by, e.expires.isoformat(), e.state(today)
        )
        for e in cfg.exceptions
    }
