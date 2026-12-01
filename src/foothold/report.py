"""Terminal rendering for findings."""

from __future__ import annotations

from rich.console import Console
from rich.table import Table
from rich.text import Text

from foothold.paths import Finding, Hop

VERDICT_STYLE = {"reachable": "bold red", "unknown": "yellow", "unreachable": "green"}
LAYER_STYLE = {"identity": "cyan", "ci": "magenta", "cloud": "blue", "data": "red"}

HOP_VERB = {
    "HOLDS": "holds",
    "AUTHENTICATES_AS": "signs in as",
    "CAN_RUN_CODE_IN": "runs code in",
    "ASSUMES_VIA_OIDC": "assumes via OIDC",
    "CAN_ESCALATE_TO": "escalates to",
    "ALLOWED": "can read",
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
    verb = HOP_VERB.get(hop.type, hop.type)
    text = Text()
    text.append(_short(hop.src), style="bold")
    text.append(f"  --{verb}-->  ")
    text.append(_short(hop.dst), style="bold")
    if hop.technique and hop.technique != "already-admin":
        text.append(f"  [{hop.technique}: {hop.technique_name}]", style="dim")
    if hop.verdict != "reachable":
        text.append(f"  ({hop.verdict})", style=VERDICT_STYLE[hop.verdict])
    return text


def print_why(console: Console, finding: Finding, evidence: dict[str, dict]) -> None:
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
    for i, hop in enumerate(finding.hops, 1):
        console.print(Text(f"\n{i}. ").append(hop_line(hop)))
        if hop.detail:
            console.print(f"   {hop.detail}", style="italic")
        for key in hop.evidence:
            ev = evidence.get(key)
            if ev is None:
                continue
            where = f"{ev['file']}:{ev['line']}" if ev["line"] and ev["line"] > 0 else ev["file"]
            console.print(Text("   evidence ", style="dim").append(where, style="cyan"))
            console.print(f"     {ev['excerpt']}", style="dim", markup=False)
