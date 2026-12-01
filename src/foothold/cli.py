"""Command-line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console

from foothold import __version__
from foothold.config import ConfigError

console = Console()


def cmd_scan(args: argparse.Namespace) -> int:
    from foothold.scan import run_scan

    root = Path(args.input)
    out = Path(args.out) if args.out else Path("scans") / f"{root.resolve().name}.rl"
    try:
        result = run_scan(root, out)
    except ConfigError as exc:
        console.print(f"[red]config error:[/red] {exc}")
        return 2
    console.print(
        f"[bold]Scanned[/bold] {root} -> {result.store} "
        f"({result.counts['nodes']} nodes, {result.counts['relationships']} relationships)"
    )
    skipped = [n for n in result.notes if n.startswith("technique ")]
    other = [n for n in result.notes if not n.startswith("technique ")]
    for note in other:
        console.print(f"  [yellow]note:[/yellow] {note}")
    if skipped and not args.verbose:
        console.print(
            f"  [dim]{len(skipped)} catalog techniques are not checked "
            f"yet: they need a resource inventory (--verbose lists them)[/dim]"
        )
    elif skipped:
        for note in skipped:
            console.print(f"  [dim]{note}[/dim]")
    if result.findings:
        from foothold.report import findings_table

        console.print()
        console.print(findings_table(result.findings))
        console.print("[dim]Run `foothold why <store> <ID>` for the evidence behind a path.[/dim]")
    else:
        console.print("[green]No path from any foothold reaches a crown jewel.[/green]")
    return 0


def _open_existing(path: str):
    from foothold.store import open_store

    if not Path(path).exists():
        console.print(f"[red]no store at {path}[/red] (run `foothold scan` first)")
        return None
    return open_store(path)


def cmd_paths(args: argparse.Namespace) -> int:
    from foothold.paths import load_findings
    from foothold.report import findings_table

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        findings = load_findings(db)
    if args.to:
        findings = [f for f in findings if args.to in f.jewel["key"]]
    if args.json:
        import json
        from dataclasses import asdict

        print(json.dumps([asdict(f) for f in findings], indent=2))
        return 0
    console.print(findings_table(findings))
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    from foothold.paths import evidence_for, load_findings
    from foothold.report import print_why

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        findings = {f.id: f for f in load_findings(db)}
        finding = findings.get(args.finding)
        if finding is None:
            console.print(f"[red]no finding {args.finding}[/red]; known: {', '.join(findings)}")
            return 2
        keys = [k for hop in finding.hops for k in hop.evidence]
        evidence = evidence_for(db, keys)
    print_why(console, finding, evidence)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="foothold",
        description="Attack paths across developer identities, GitHub Actions and AWS IAM.",
    )
    parser.add_argument("--version", action="version", version=f"foothold {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    scan = sub.add_parser("scan", help="build the graph for an input folder")
    scan.add_argument("input", help="folder containing foothold.yml")
    scan.add_argument("--out", help="Relate store to write (default: scans/<name>.rl)")
    scan.add_argument("-v", "--verbose", action="store_true", help="list every note")
    scan.set_defaults(func=cmd_scan)

    paths = sub.add_parser("paths", help="list attack paths in a scan")
    paths.add_argument("store", help="Relate store written by `foothold scan`")
    paths.add_argument("--to", help="only paths to crown jewels whose ARN contains this text")
    paths.add_argument("--json", action="store_true", help="print JSON")
    paths.set_defaults(func=cmd_paths)

    why = sub.add_parser("why", help="show the evidence for every hop of one path")
    why.add_argument("store", help="Relate store written by `foothold scan`")
    why.add_argument("finding", help="finding ID, for example F-1a2b3c")
    why.set_defaults(func=cmd_why)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
