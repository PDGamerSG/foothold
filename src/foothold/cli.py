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


def _load_side(path: str, tmp: Path, name: str) -> tuple[list, dict[str, str]]:
    """Findings and flow verdicts from a store, or from an input folder scanned now."""
    from foothold.flows import load_flows
    from foothold.paths import load_findings
    from foothold.scan import run_scan
    from foothold.store import open_store

    p = Path(path)
    if p.is_dir() and (p / "foothold.yml").exists():
        result = run_scan(p, tmp / f"{name}.rl")
        return result.findings, {f.id: f.verdict for f in result.flows}
    if not p.exists():
        raise FileNotFoundError(path)
    with open_store(p) as db:
        flows = {k: v["verdict"] for k, v in load_flows(db).items()}
        return load_findings(db), flows


def cmd_diff(args: argparse.Namespace) -> int:
    import json
    import tempfile
    from dataclasses import asdict

    from foothold.diff import diff_findings, to_markdown
    from foothold.report import print_diff

    with tempfile.TemporaryDirectory(prefix="foothold-diff-") as tmp:
        try:
            base, base_flows = _load_side(args.base, Path(tmp), "base")
            head, head_flows = _load_side(args.head, Path(tmp), "head")
        except FileNotFoundError as exc:
            console.print(f"[red]not found:[/red] {exc}")
            return 2
        except ConfigError as exc:
            console.print(f"[red]config error:[/red] {exc}")
            return 2
    d = diff_findings(base, head, base_flows, head_flows)
    if args.json:
        print(json.dumps(asdict(d), indent=2))
    elif args.markdown:
        print(to_markdown(d), end="")
    else:
        print_diff(console, d)
    if args.fail_on_new and (d.regressions or d.broken_flows):
        return 1
    return 0


def cmd_fix(args: argparse.Namespace) -> int:
    import json

    from foothold.fixes.verify import plan_fixes
    from foothold.report import plans_table, print_plan

    if not args.all and not args.finding:
        console.print("[red]give a finding ID, or --all[/red]")
        return 2
    root = Path(args.input)
    resolve = None
    if args.resolve_shas:
        from foothold.fixes.refs import resolve_sha

        resolve = resolve_sha
    try:
        plans = plan_fixes(
            root,
            None if args.all else [args.finding],
            resolve=resolve,
            max_steps=args.max_steps,
        )
    except ConfigError as exc:
        console.print(f"[red]config error:[/red] {exc}")
        return 2
    except KeyError as exc:
        console.print(f"[red]no finding {exc.args[0]} in a fresh scan of {root}[/red]")
        return 2

    if args.json:
        print(json.dumps([p.to_dict() for p in plans], indent=2))
    elif args.all:
        console.print(plans_table(plans))
    else:
        print_plan(console, plans[0])

    if args.patch:
        best = plans[0].best
        if best is None:
            console.print("[yellow]no fix to write[/yellow]")
        else:
            Path(args.patch).write_text(best.diff)
            console.print(f"[dim]Wrote {args.patch} (apply inside {root} with git apply)[/dim]")

    store = Path(args.store) if args.store else Path("scans") / f"{root.resolve().name}.rl"
    if store.exists():
        from foothold.fixes.record import record_plan, store_matches_inputs
        from foothold.store import open_store

        with open_store(store) as db:
            if store_matches_inputs(db, root):
                n = sum(record_plan(db, p) for p in plans)
                if not args.json:
                    console.print(f"[dim]Recorded {n} tested fixes in {store}.[/dim]")
            elif not args.json:
                console.print(
                    f"[yellow]{store} was scanned from different inputs; "
                    "results not recorded (run `foothold scan` again)[/yellow]"
                )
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

    diff = sub.add_parser("diff", help="paths a change opens or closes, and flows it breaks")
    diff.add_argument("base", help="store or input folder before the change")
    diff.add_argument("head", help="store or input folder after the change")
    fmt = diff.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="print JSON")
    fmt.add_argument("--markdown", action="store_true", help="print a pull request comment")
    diff.add_argument(
        "--fail-on-new",
        action="store_true",
        help="exit 1 if a path opens or gets stronger, or an intended flow breaks",
    )
    diff.set_defaults(func=cmd_diff)

    fix = sub.add_parser("fix", help="test candidate fixes for a path and pick the best")
    fix.add_argument("input", help="folder containing foothold.yml")
    fix.add_argument("finding", nargs="?", help="finding ID, for example F-1a2b3c")
    fix.add_argument("--all", action="store_true", help="find the best fix for every path")
    fix.add_argument("--store", help="store to record results in (default: scans/<name>.rl)")
    fix.add_argument("--patch", help="write the best fix as a patch file")
    fix.add_argument("--json", action="store_true", help="print JSON")
    fix.add_argument(
        "--resolve-shas",
        action="store_true",
        help="look up commit SHAs for unpinned actions with git ls-remote (network)",
    )
    fix.add_argument("--max-steps", type=int, default=3, help="edits in a combined fix")
    fix.set_defaults(func=cmd_fix)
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
