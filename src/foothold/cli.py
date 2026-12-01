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
