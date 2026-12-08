"""Terminal rendering for findings."""

from __future__ import annotations

from rich.console import Console
from rich.table import Table
from rich.text import Text

from foothold.paths import Finding, Hop
from foothold.vocab import ATTACK_NAMES, CLI_VERB, attack_ids_for, verb

VERDICT_STYLE = {"reachable": "bold red", "unknown": "yellow", "unreachable": "green"}
LAYER_STYLE = {
    "identity": "cyan",
    "agent": "green",
    "ci": "magenta",
    "cloud": "blue",
    "data": "red",
}


def _short(node: dict) -> str:
    name = node.get("name") or node["key"]
    if node.get("label") == "Job":
        return node["key"].replace(".github/workflows/", "")
    return str(name)


def findings_table(findings: list[Finding], title: str = "Attack paths") -> Table:
    table = Table(title=title, title_justify="left", show_lines=False)
    table.add_column("ID", style="bold")
    table.add_column("Foothold")
    table.add_column("Crown jewel")
    table.add_column("Layers")
    table.add_column("Hops", justify="right")
    table.add_column("Verdict")
    for f in findings:
        layers = Text(" > ").join(
            Text(layer, style=LAYER_STYLE.get(layer, "")) for layer in f.layers
        )
        alt = f" (+{f.alternatives})" if f.alternatives else ""
        table.add_row(
            f.id,
            _short(f.foothold),
            _short(f.jewel),
            layers,
            f"{len(f.hops)}{alt}",
            Text(f.verdict, style=VERDICT_STYLE[f.verdict]),
        )
    return table


def hop_line(hop: Hop) -> Text:
    word = verb(CLI_VERB, hop.type)
    text = Text()
    text.append(_short(hop.src), style="bold")
    text.append(f"  --{word}-->  ")
    text.append(_short(hop.dst), style="bold")
    if hop.technique and hop.technique != "already-admin":
        text.append(f"  [{hop.technique}: {hop.technique_name}]", style="dim")
    if hop.verdict != "reachable":
        text.append(f"  ({hop.verdict})", style=VERDICT_STYLE[hop.verdict])
    return text


def print_why(
    console: Console, finding: Finding, evidence: dict[str, dict], exception: dict | None = None
) -> None:
    style = VERDICT_STYLE[finding.verdict]
    console.print(
        Text.assemble(
            (f"{finding.id} ", "bold"),
            (finding.verdict.upper(), style),
            f": {_short(finding.foothold)} reaches {_short(finding.jewel)} in "
            f"{len(finding.hops)} hops across {', '.join(finding.layers)}",
        )
    )
    if finding.alternatives:
        console.print(f"  {finding.alternatives} other route(s) reach the same jewel.", style="dim")
    if exception:
        when, why = exception["expires"], exception["reason"]
        if exception.get("state") == "active":
            msg = f"  Accepted risk until {when} ({why}), approved by {exception['approved_by']}."
            console.print(Text(msg, style="green"))
        else:
            msg = f"  The exception for this finding expired on {when} ({why})."
            console.print(Text(msg, style="bold red"))
    if finding.model_dependent:
        console.print(
            "  Depends on model behaviour: an AI agent on this route acts only if it follows "
            "text an outsider wrote. Reported as unknown, never as reachable.",
            style="yellow",
        )
    for i, hop in enumerate(finding.hops, 1):
        console.print(Text(f"\n{i}. ").append(hop_line(hop)))
        if hop.detail:
            console.print(f"   {hop.detail}", style="italic", markup=False, emoji=False)
        tags = attack_ids_for(hop)
        if tags:
            names = "; ".join(f"{t} {ATTACK_NAMES[t]}" for t in tags)
            console.print(f"   ATT&CK {names}", style="dim", markup=False, emoji=False)
        for key in hop.evidence:
            ev = evidence.get(key)
            if ev is None:
                continue
            where = f"{ev['file']}:{ev['line']}" if ev["line"] and ev["line"] > 0 else ev["file"]
            console.print(Text("   evidence ", style="dim").append(where, style="cyan"))
            console.print(f"     {ev['excerpt']}", style="dim", markup=False, emoji=False)


# ---- diff ---------------------------------------------------------------------


def print_diff(console: Console, d) -> None:
    from foothold.diff import SCOPE_UNAVAILABLE, ScanDiff

    assert isinstance(d, ScanDiff)
    if d.scope_comparable is False:
        console.print(SCOPE_UNAVAILABLE, style="yellow")
    if d.scope_lost:
        console.print("Scan scope lost", style="bold yellow")
        for entry in d.scope_lost:
            console.print(Text(f"  - {entry}"))
    if d.empty:
        console.print("[green]No attack path or intended flow changed.[/green]")
        _print_exceptions(console, d)
        return
    console.print(
        Text.assemble(
            (f"{len(d.opened)} opened", "bold red" if d.opened else ""),
            ", ",
            (f"{len(d.closed)} closed", "bold green" if d.closed else ""),
            f", {len(d.changed)} changed, {d.unchanged} unchanged",
        )
    )
    if d.opened or d.closed or d.changed:
        table = Table(show_lines=False)
        table.add_column("Change")
        table.add_column("ID", style="bold")
        table.add_column("Foothold")
        table.add_column("Crown jewel")
        table.add_column("Detail")
        style = {"opened": "bold red", "closed": "green", "changed": "yellow"}
        for c in d.opened + d.changed + d.closed:
            f = c.finding
            detail = "; ".join(c.reasons) or f"{f.verdict}, {len(f.hops)} hops"
            if c.kind == "closed":
                detail = f"was {detail}"
            table.add_row(
                Text(c.kind, style=style[c.kind]),
                c.id,
                _short(f.foothold),
                _short(f.jewel),
                detail,
            )
        console.print(table)
    for fc in d.flows:
        mark = "[bold red]broken[/bold red]" if fc.broken else "changed"
        console.print(
            f"intended flow [bold]{fc.id}[/bold]: {fc.base or 'absent'} -> "
            f"{fc.head or 'absent'} ({mark})"
        )
    _print_exceptions(console, d)


def _print_exceptions(console: Console, d) -> None:
    from foothold.diff import _exception_lines

    for line in _exception_lines(d):
        if not line:
            continue
        text = line.replace("**", "").replace("`", "")
        style = "bold" if line.startswith("**") else ("red" if "no longer" in text else "")
        console.print(Text(text, style=style))


# ---- fixes --------------------------------------------------------------------

STATUS_STYLE = {
    "accepted": "bold green",
    "breaks-intended": "red",
    "opens-paths": "red",
    "partial": "yellow",
    "no-effect": "dim",
    "error": "red",
}


def print_plan(console: Console, plan, *, show_diff: bool = True) -> None:
    from rich.syntax import Syntax

    from foothold.fixes.verify import FixPlan

    assert isinstance(plan, FixPlan)
    f = plan.finding
    routes = f.alternatives + 1
    console.print(
        Text.assemble(
            (f"{f.id} ", "bold"),
            f"{_short(f.foothold)} reaches {_short(f.jewel)} ",
            (f"({routes} route{'s' if routes > 1 else ''})", "dim"),
        )
    )
    console.print(
        f"Tested {len(plan.results)} candidate fixes, each on a fresh copy of the inputs:",
        style="dim",
    )
    table = Table(show_header=True, show_lines=False, box=None, pad_edge=False)
    table.add_column("Result")
    table.add_column("Candidate")
    table.add_column("Effect")
    table.add_column("Edit", justify="right")
    for r in plan.results:
        label = Text(r.status, style=STATUS_STYLE[r.status])
        if plan.best is r:
            label.append("  best", style="bold green")
        table.add_row(label, r.candidate.title, r.summary(), _lines(r.lines_changed))
    console.print(table)
    console.print()
    best = plan.best
    if best is None:
        console.print(
            "[yellow]No tested fix closes this path and keeps every intended flow.[/yellow]"
        )
        return
    kind = f"combined fix ({len(plan.steps)} edits)" if plan.combined else "fix"
    console.print(
        Text.assemble(("Best tested ", "bold"), (kind, "bold"), ": ", best.candidate.title)
    )
    if plan.combined:
        for i, step in enumerate(plan.steps, 1):
            console.print(f"  step {i}: {step.candidate.title} ({step.summary()})", style="dim")
    console.print(f"  {best.candidate.rationale}", style="italic")
    console.print(f"  {best.summary()}; keeps every intended flow.", style="green")
    for need in best.candidate.needs:
        console.print(f"  [yellow]before merging:[/yellow] {need}")
    if show_diff and best.diff:
        console.print()
        console.print(
            Syntax(best.diff, "diff", theme="ansi_dark", background_color="default", word_wrap=True)
        )


def _lines(n: int) -> str:
    return f"{n} line" if n == 1 else f"{n} lines"


def plans_table(plans) -> Table:
    table = Table(title="Best tested fix per path", title_justify="left")
    table.add_column("ID", style="bold")
    table.add_column("Foothold")
    table.add_column("Crown jewel")
    table.add_column("Best tested fix")
    table.add_column("Edit", justify="right")
    for plan in plans:
        f, best = plan.finding, plan.best
        if best is None:
            fix = Text("none found", style="yellow")
            size = ""
        else:
            fix = Text(best.candidate.title)
            if plan.combined:
                fix = Text(f"{len(plan.steps)} edits: ").append(best.candidate.title)
            size = _lines(best.lines_changed)
        table.add_row(f.id, _short(f.foothold), _short(f.jewel), fix, size)
    return table


def print_decision(console: Console, decision) -> None:
    from foothold.agent import Decision

    assert isinstance(decision, Decision)
    console.print()
    who = "rules" if decision.decided_by == "rules" else decision.decided_by
    console.print(Text.assemble(("Decision", "bold"), (f" ({who})", "dim")))
    if decision.recommended is None:
        console.print(f"  {decision.summary}", style="yellow")
    else:
        console.print(Text.assemble("  merge ", (decision.recommended, "bold green")))
        console.print(f"  {decision.summary}")
    for claim in decision.claims:
        console.print(Text("  - ").append(claim.text))
        console.print(f"    cites {', '.join(claim.cites)}", style="dim")
    for p in decision.proposals:
        console.print(
            Text("  proposed and tested: ", style="dim")
            .append(p.candidate.title)
            .append(f" ({p.status})", style=STATUS_STYLE.get(p.status, ""))
        )
    if decision.dropped_claims:
        console.print(
            f"  {decision.dropped_claims} claim(s) dropped: they cited nothing in the store",
            style="yellow",
        )
    for note in decision.notes:
        console.print(f"  note: {note}", style="yellow")


def _cell(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "" if value is None else str(value)


def rows_table(rows: list[dict], title: str | None = None, columns: list[str] | None = None):
    """Any query result as a table, one column per returned name."""
    cols = columns or (list(rows[0]) if rows else [])
    table = Table(title=title, title_justify="left", show_lines=False)
    for c in cols:
        table.add_column(c, overflow="fold")
    for r in rows:
        table.add_row(*(Text(_cell(r.get(c))) for c in cols))
    return table
