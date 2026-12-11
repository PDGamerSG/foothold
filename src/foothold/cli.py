"""Command-line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.markup import escape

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
    return open_store(path, readonly=True)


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
    if args.sarif:
        return _write_sarif(args, findings)
    console.print(findings_table(findings))
    return 0


def _write_sarif(args: argparse.Namespace, findings: list) -> int:
    import json

    from foothold.paths import evidence_for
    from foothold.sarif import to_sarif
    from foothold.store import query

    with _open_existing(args.store) as db:
        keys = sorted({k for f in findings for h in f.hops for k in h.evidence})
        evidence = evidence_for(db, keys)
        fixes = {
            r["x"]["finding"]: r["x"]
            for r in query(db, "MATCH (x:Fix {best: true}) RETURN x {.*} AS x")
        }
        exceptions = {
            r["x"]["finding"]: r["x"] for r in query(db, "MATCH (x:Exception) RETURN x {.*} AS x")
        }
    log = to_sarif(findings, evidence, fixes, args.uri_base or "", exceptions)
    text = json.dumps(log, indent=2)
    if args.sarif == "-":
        print(text)
    else:
        Path(args.sarif).write_text(text + "\n")
        console.print(f"Wrote {len(findings)} results to {args.sarif}")
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    from foothold.paths import evidence_for, load_findings
    from foothold.report import print_why
    from foothold.store import query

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
        exc = query(db, "MATCH (x:Exception {finding: $id}) RETURN x {.*} AS x", {"id": finding.id})
    print_why(console, finding, evidence, exc[0]["x"] if exc else None)
    return 0


def _load_side(path: str, tmp: Path, name: str):
    """Findings, flow verdicts, scope and exceptions from a store or a freshly scanned
    input folder."""
    from foothold.diff import Accepted, accepted_from_config
    from foothold.flows import load_flows
    from foothold.paths import attach_routes, load_findings
    from foothold.scan import run_scan
    from foothold.store import open_store, query

    p = Path(path)
    if p.is_dir() and (p / "foothold.yml").exists():
        result = run_scan(p, tmp / f"{name}.rl")
        flows = {f.id: f.verdict for f in result.flows}
        return result.findings, flows, result.scope, accepted_from_config(result.build.cfg)
    if not p.exists():
        raise FileNotFoundError(path)
    with open_store(p, readonly=True) as db:
        flows = {k: v["verdict"] for k, v in load_flows(db).items()}
        rows = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s.scope AS scope")
        exceptions = {
            r["f"]: Accepted(r["f"], r["reason"], r["by"], r["expires"], r["state"])
            for r in query(
                db,
                "MATCH (x:Exception) RETURN x.finding AS f, x.reason AS reason, "
                "x.approved_by AS by, x.expires AS expires, x.state AS state",
            )
        }
        findings = load_findings(db)
        attach_routes(db, findings)
        return findings, flows, rows[0]["scope"] if rows else None, exceptions


def cmd_diff(args: argparse.Namespace) -> int:
    import json
    import tempfile
    from dataclasses import asdict

    from foothold.diff import diff_findings, judge_exceptions, to_markdown
    from foothold.report import print_diff

    with tempfile.TemporaryDirectory(prefix="foothold-diff-") as tmp:
        try:
            base, base_flows, base_scope, base_ex = _load_side(args.base, Path(tmp), "base")
            head, head_flows, head_scope, head_ex = _load_side(args.head, Path(tmp), "head")
        except FileNotFoundError as exc:
            console.print(f"[red]not found:[/red] {exc}")
            return 2
        except ConfigError as exc:
            console.print(f"[red]config error:[/red] {exc}")
            return 2
    d = diff_findings(base, head, base_flows, head_flows)
    judge_exceptions(d, base, head, base_ex, head_ex)
    base_dir, head_dir = Path(args.base), Path(args.head)
    if all(p.is_dir() and (p / "foothold.yml").exists() for p in (base_dir, head_dir)):
        from foothold import declarations

        declarations.judge(d, declarations.compare(base_dir, head_dir))
    if args.history:
        if not Path(args.history).exists():
            console.print(f"[red]no history store at {escape(args.history)}[/red]")
            return 2
        from foothold import history
        from foothold.store import open_store

        with open_store(args.history, readonly=True) as hdb:
            d.reopened = history.reopens(hdb, [c.id for c in d.opened])
    d.scope_comparable = base_scope is not None and head_scope is not None
    if base_scope is not None and head_scope is not None:
        d.scope_lost = sorted(set(base_scope).difference(head_scope))
    fixes = None
    if args.suggest_fixes:
        head_dir = Path(args.head)
        if not (head_dir.is_dir() and (head_dir / "foothold.yml").exists()):
            print("--suggest-fixes needs the head side to be an input folder", file=sys.stderr)
            return 2
        from foothold.fixes.verify import plan_fixes

        ids = [c.id for c in d.opened[:5]]
        fixes = {p.finding.id: p for p in plan_fixes(head_dir, ids)} if ids else {}
    if args.markdown_out:
        try:
            Path(args.markdown_out).write_text(to_markdown(d, fixes), encoding="utf-8")
        except OSError as exc:
            print(f"Could not write Markdown report: {exc}", file=sys.stderr)
            return 2
    if args.json:
        out = asdict(d)
        out["regressions"] = [c.id for c in d.regressions]
        out["broken_flows"] = [f.id for f in d.broken_flows]
        out["exception_failures"] = [e.finding for e in d.exception_failures]
        print(json.dumps(out, indent=2))
    elif args.markdown:
        print(to_markdown(d, fixes), end="")
    else:
        print_diff(console, d)
    if args.fail_on_new and d.failures:
        return 1
    if args.fail_on_scope_loss and (not d.scope_comparable or d.scope_lost):
        return 1
    return 0


def cmd_fix(args: argparse.Namespace) -> int:
    import json
    import tempfile

    from foothold.fixes.verify import plan_fixes
    from foothold.report import plans_table, print_decision, print_plan
    from foothold.scan import run_scan

    if args.plan:
        return _fix_plan(args)
    if not args.all and not args.finding:
        console.print("[red]give a finding ID, --all or --plan[/red]")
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

    store = Path(args.store) if args.store else Path("scans") / f"{root.resolve().name}.rl"
    with tempfile.TemporaryDirectory(prefix="foothold-store-") as tmp:
        store_ok = _store_for(store, root)
        if not store_ok and args.agent:
            # The agent reads the scan through Relate, so it needs a store that
            # matches these inputs.
            store = Path(tmp) / "scan.rl"
            run_scan(root, store)
            store_ok = True
        decisions = [_decide(p, root, store if store_ok else None, args) for p in plans]

        if args.json:
            out = []
            for p, d in zip(plans, decisions, strict=True):
                item = p.to_dict()
                item["decision"] = d.to_dict()
                out.append(item)
            print(json.dumps(out, indent=2))
        elif args.all:
            console.print(plans_table(plans))
        else:
            print_plan(console, plans[0])
            print_decision(console, decisions[0])

        if args.patch:
            best = next(
                (
                    r
                    for r in _results(plans[0], decisions[0])
                    if r.candidate.id == decisions[0].recommended
                ),
                None,
            )
            if best is None:
                console.print("[yellow]no fix to write[/yellow]")
            else:
                Path(args.patch).write_text(best.diff)
                if not args.json:
                    console.print(
                        f"[dim]Wrote {args.patch} (apply inside {root} with git apply)[/dim]"
                    )

        if store_ok and store.parent != Path(tmp):
            n = 0
            for p, d in zip(plans, decisions, strict=True):
                p.results = _results(p, d)
                n += record_plan_in(store, p, d)
            if not args.json:
                console.print(
                    f"[dim]Recorded {n} tested fix{'' if n == 1 else 'es'} in {store}.[/dim]"
                )
        elif store.exists() and not store_ok and not args.json:
            console.print(
                f"[yellow]{store} was scanned from different inputs; "
                "results not recorded (run `foothold scan` again)[/yellow]"
            )
    return 0


def _fix_plan(args: argparse.Namespace) -> int:
    """fix --plan: tested patches picked greedily to close every path, proven together."""
    import json
    import re
    import tempfile

    from foothold import plan
    from foothold.fixes.record import record_plan
    from foothold.fixes.verify import plan_fixes
    from foothold.scan import run_scan
    from foothold.store import open_store, query

    root = Path(args.input)
    resolve = None
    if args.resolve_shas:
        from foothold.fixes.refs import resolve_sha

        resolve = resolve_sha
    store = Path(args.store) if args.store else Path("scans") / f"{root.resolve().name}.rl"
    say = (lambda *a: None) if args.json else console.print
    with tempfile.TemporaryDirectory(prefix="foothold-plan-store-") as tmp:
        try:
            keep = _store_for(store, root)
            if not keep:
                store = Path(tmp) / "scan.rl"
                run_scan(root, store)
            with open_store(store, readonly=True) as db:
                tested = query(db, "MATCH (x:Fix) RETURN count(x) AS n")[0]["n"]
            if not tested:
                say("[dim]No tested fixes recorded yet; testing fixes for every path...[/dim]")
                plans = plan_fixes(root, None, resolve=resolve, max_steps=args.max_steps)
                with open_store(store) as db:
                    for p in plans:
                        record_plan(db, p)
            with open_store(store, readonly=True) as db:
                steps, _needs = plan.choose_with_needs(db)
                closes = plan.closes_of(db)
                accepted = {
                    r["f"]: r["e"]
                    for r in query(
                        db,
                        "MATCH (x:Exception {state: 'active'}) RETURN x.finding AS f, "
                        "x.expires AS e",
                    )
                }
            expect = sorted({f for step in steps for f in closes.get(step, [])})
            result = plan.verify(root, steps, resolve, expect)
        except ConfigError as exc:
            console.print(f"[red]config error:[/red] {exc}")
            return 2
        if keep:
            with open_store(store) as db:
                plan.record(db, result)

    if args.patch_dir:
        out = Path(args.patch_dir)
        out.mkdir(parents=True, exist_ok=True)
        for i, cid in enumerate(result.steps, 1):
            slug = re.sub(r"[^A-Za-z0-9]+", "-", cid).strip("-")[:60]
            (out / f"{i:02d}-{slug}.patch").write_text(result.step_patches[cid])
        (out / "plan.patch").write_text(result.patch)
    if args.patch:
        Path(args.patch).write_text(result.patch)

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.verified else 1
    console.print(f"[bold]Remediation plan for {escape(str(root))}[/bold]")
    for i, cid in enumerate(result.steps, 1):
        console.print(f"{i}. [bold]{escape(result.titles.get(cid, cid))}[/bold]")
        console.print(f"   [dim]{escape(cid)}[/dim]")
        if closes.get(cid):
            console.print(f"   closed on its own: {', '.join(closes[cid])}")
        for need in result.needs.get(cid, []):
            console.print(f"   [yellow]before applying:[/yellow] {escape(need)}")
    for cid in result.dropped:
        console.print(f"[yellow]dropped {escape(cid)}: its edits could not be applied[/yellow]")
    n = len(result.steps)
    flows = len(result.broken_flows)
    status = "verified as one change" if result.verified else "NOT verified"
    pending = len(result.pending)
    if result.verified and pending:
        status += (
            f" once {pending} patch{'' if pending == 1 else 'es'} "
            f"{'gets its' if pending == 1 else 'get their'} manual input (see 'before applying')"
        )
    console.print(
        f"{n} patch{'' if n == 1 else 'es'} close {len(result.closed)} of {result.total} "
        f"paths; {flows} intended flow{'' if flows == 1 else 's'} broken; {status}"
    )
    if result.remaining:
        console.print(f"[yellow]still open:[/yellow] {', '.join(result.remaining)}")
    if result.uncovered:
        names = [
            f"{fid} (accepted until {accepted[fid]})" if fid in accepted else fid
            for fid in result.uncovered
        ]
        console.print(
            f"No tested fix keeps every intended flow for: {', '.join(names)} "
            "(see `foothold fix` for what was tried)"
        )
    if result.opened:
        console.print(f"[red]opened or strengthened:[/red] {', '.join(result.opened)}")
    if result.broken_flows:
        console.print(f"[red]broken intended flows:[/red] {', '.join(result.broken_flows)}")
    if args.patch_dir:
        console.print(
            f"[dim]Wrote {n} step patch{'' if n == 1 else 'es'} (apply in order) and "
            f"plan.patch to {escape(args.patch_dir)}[/dim]"
        )
    if keep:
        console.print(f"[dim]Recorded the plan in {escape(str(store))}.[/dim]")
    return 0 if result.verified else 1


def _results(plan, decision) -> list:
    """Tested results plus the agent's own proposals, without duplicates."""
    out = list(plan.results)
    if plan.best is not None and plan.best not in out:
        out.insert(0, plan.best)
    out.extend(r for r in decision.proposals if r not in out)
    return out


def _store_for(store: Path, root: Path) -> bool:
    if not store.exists():
        return False
    from foothold.fixes.record import store_matches_inputs
    from foothold.store import open_store

    with open_store(store, readonly=True) as db:
        return store_matches_inputs(db, root)


def record_plan_in(store: Path, plan, decision) -> int:
    from foothold.agent import record_decision
    from foothold.fixes.record import record_plan
    from foothold.store import open_store

    with open_store(store) as db:
        n = record_plan(db, plan)
    record_decision(store, decision)
    return n


def _decide(plan, root: Path, store: Path | None, args: argparse.Namespace):
    from foothold.agent import decide_by_rules

    rules = decide_by_rules(plan)
    if not args.agent:
        return rules
    if args.provider == "sarvam":
        return _decide_sarvam(plan, root, store, args, rules)
    try:
        import anthropic

        from foothold.agent import decide_with_claude
    except ImportError:
        rules.notes.append("the agent needs the optional extra: uv sync --extra agent")
        return rules
    import asyncio

    try:
        model = args.model or "claude-opus-5-5"
        return asyncio.run(decide_with_claude(plan, root, store, model=model, effort=args.effort))
    except Exception as exc:  # noqa: BLE001 - every failure falls back to the rules
        rules.notes.append(_agent_failure(_leaf(exc), anthropic) + "; kept the rules decision")
    return rules


def _decide_sarvam(plan, root: Path, store: Path | None, args: argparse.Namespace, rules):
    import asyncio

    from foothold.agent import SARVAM_MODEL, SarvamError, decide_with_sarvam, sarvam_post

    try:
        post = sarvam_post()
        model = args.model or SARVAM_MODEL
        return asyncio.run(decide_with_sarvam(plan, root, store, post=post, model=model))
    except SarvamError as exc:
        rules.notes.append(f"{exc}; kept the rules decision")
    except Exception as exc:  # noqa: BLE001 - every failure falls back to the rules
        exc = _leaf(exc)
        if isinstance(exc, SarvamError):
            rules.notes.append(f"{exc}; kept the rules decision")
        else:
            rules.notes.append(f"agent failed: {type(exc).__name__}; kept the rules decision")
    return rules


def _leaf(exc: BaseException) -> BaseException:
    """The first real error inside nested exception groups (from the MCP task group)."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _agent_failure(exc: BaseException, anthropic) -> str:
    if isinstance(exc, anthropic.AuthenticationError) or (
        isinstance(exc, TypeError) and "authentication" in str(exc)
    ):
        return "no Anthropic credentials (set ANTHROPIC_API_KEY)"
    if isinstance(exc, anthropic.RateLimitError):
        return "rate limited by the Anthropic API"
    if isinstance(exc, anthropic.APIStatusError):
        return f"Anthropic API error {exc.status_code}"
    if isinstance(exc, anthropic.APIConnectionError):
        return "could not reach the Anthropic API"
    return f"agent failed: {type(exc).__name__}: {exc}"


def cmd_gate(args: argparse.Namespace) -> int:
    import json
    import shlex
    import shutil

    from foothold import gate_adapters

    agent = args.agent
    if agent in gate_adapters.NOT_YET:
        print(
            f"foothold gate: {agent} is not supported yet: {gate_adapters.NOT_YET[agent]}",
            file=sys.stderr,
        )
        return 2
    root = Path(args.input).resolve()
    if args.print_config:
        exe = shutil.which("foothold")
        cmd = [exe] if exe else [sys.executable, "-m", "foothold"]
        extra = [] if agent == "claude" else ["--agent", agent]
        where, config = gate_adapters.config(agent, shlex.join([*cmd, "gate", str(root), *extra]))
        print(json.dumps(config, indent=2))
        print(f"Add this to {where}.", file=sys.stderr)
        return 0
    try:
        event = json.load(sys.stdin)
    except ValueError as exc:
        print(f"foothold gate: expected a hook event as JSON on stdin ({exc})", file=sys.stderr)
        return 1
    if not isinstance(event, dict):
        print("foothold gate: expected a JSON object on stdin", file=sys.stderr)
        return 1
    try:
        result = gate_adapters.decide(agent, root, event)
    except gate_adapters.UnknownEvent as exc:
        print(f"foothold gate: no decision, {exc}", file=sys.stderr)
        return 0
    except Exception as exc:  # a broken hook must not stop the agent's edit
        print(f"foothold gate: cannot check the edit against {root}: {exc}", file=sys.stderr)
        return 1
    out = gate_adapters.output(agent, result)
    if out is not None:
        print(json.dumps(out))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import json
    import os
    import shutil

    relate = shutil.which("relate")
    store = Path(args.store).resolve()
    argv = ["serve", "--database", str(store), "--read-only", "--mcp"]
    argv.append(str(args.mcp_port) if args.mcp_port else "stdio")
    if args.http:
        argv += ["--http", str(args.http)]
    err = Console(stderr=True)
    from foothold.store import copy_store, relate_cli_problem, relate_db_version

    mismatch = relate_cli_problem(relate) if relate else None
    if args.print_config:
        config = {"mcpServers": {"foothold": {"command": "relate", "args": argv}}}
        print(json.dumps(config, indent=2))
        if mismatch:
            err.print(
                f"[yellow]warning:[/yellow] {mismatch}. Install relate "
                f"v{relate_db_version()} before an MCP client opens this store with it."
            )
        return 0
    if relate is None:
        err.print(
            "[red]the relate CLI is not on PATH[/red]; install it from "
            "https://relatedb.ai/docs/get-started/install/"
        )
        return 2
    if not store.exists():
        err.print(f"[red]no store at {store}[/red] (run `foothold scan` first)")
        return 2
    os.environ["DO_NOT_TRACK"] = "1"
    if mismatch:
        # Never let a CLI from another release open the original: serve a copy that is
        # removed on exit.
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory(prefix="foothold-serve-") as tmp:
            copy = copy_store(store, Path(tmp) / store.name)
            argv[2] = str(copy)
            err.print(
                f"[yellow]{mismatch}.[/yellow] Serving a temporary copy of {store} so the "
                "original is never rewritten."
            )
            err.print("[dim]Read-only: tools read_cypher and get_schema only.[/dim]")
            try:
                return subprocess.run([relate, *argv], check=False).returncode
            except KeyboardInterrupt:
                return 130
    # stdout belongs to the MCP protocol when serving over stdio; talk on stderr.
    err.print(f"[dim]Serving {store} read-only: tools read_cypher and get_schema only.[/dim]")
    os.execv(relate, [relate, *argv])
    return 0  # not reached


def _print_rows(rows: list[dict], as_json: bool, title: str | None = None) -> None:
    import json

    from foothold.queries import plain
    from foothold.report import rows_table

    if as_json:
        print(json.dumps(plain(rows), indent=2))
    elif not rows:
        console.print("[dim]no rows[/dim]")
    else:
        console.print(rows_table(plain(rows), title))


def cmd_query(args: argparse.Namespace) -> int:
    from foothold import queries

    if args.list:
        rows = [
            {"name": q.name, "parameters": ", ".join(q.params), "question": q.question}
            for q in queries.CATALOG.values()
        ]
        _print_rows(rows, args.json, "Named queries")
        return 0
    if bool(args.name) == bool(args.cypher):
        console.print("[red]give either a Cypher query or --name NAME (or --list)[/red]")
        return 2
    params: dict[str, str] = {}
    for item in args.param or []:
        key, sep, value = item.partition("=")
        if not sep:
            console.print(f"[red]--param needs key=value, got {item!r}[/red]")
            return 2
        params[key] = value
    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        try:
            if args.name:
                rows = queries.run(db, args.name, **params)
            else:
                from foothold.store import query

                rows = query(db, args.cypher, params)
        except KeyError:
            console.print(f"[red]no query named {args.name}[/red]; see `foothold query --list`")
            return 2
        except TypeError as exc:
            console.print(f"[red]{exc}[/red] (pass --param name=value)")
            return 2
        except RuntimeError as exc:
            Console(stderr=True).print(f"[red]query failed:[/red] {exc}")
            return 2
    _print_rows(rows, args.json, args.name)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    import json
    import tempfile

    from foothold import policies
    from foothold.store import open_store

    extra: list = []
    try:
        for f in args.policy or []:
            extra += policies.load_file(f)
        target = Path(args.store)
        if target.is_dir() and (target / "foothold.yml").is_file():
            extra = policies.load_file(target) + extra
        chosen = policies.select(extra, args.only, built_in=not args.no_built_in)
    except policies.PolicyError as exc:
        console.print(f"[red]policy error:[/red] {exc}")
        return 2
    if args.list:
        rows = [
            {"id": p.id, "severity": p.severity, "title": p.title, "source": p.source}
            for p in chosen
        ]
        _print_rows(rows, args.json, "Policies")
        return 0
    with tempfile.TemporaryDirectory(prefix="foothold-check-") as tmp:
        if target.is_dir():
            from foothold.scan import run_scan

            try:
                store = run_scan(target, Path(tmp) / "scan.rl").store
            except ConfigError as exc:
                console.print(f"[red]config error:[/red] {exc}")
                return 2
            ctx = open_store(store, readonly=True)
        else:
            ctx = _open_existing(args.store)
            if ctx is None:
                return 2
        with ctx as db:
            results = policies.run(db, chosen)
    if args.sarif:
        Path(args.sarif).write_text(
            json.dumps(policies.sarif(results, args.uri_base or ""), indent=2) + "\n"
        )
    if args.markdown_out:
        Path(args.markdown_out).write_text(policies.markdown(results))
    if args.json:
        print(json.dumps([r.as_dict() for r in results], indent=2, default=str))
    elif args.markdown:
        print(policies.markdown(results), end="")
    else:
        print(policies.text(results))
    return 1 if policies.failing(results, args.fail_on) else 0


def cmd_export(args: argparse.Namespace) -> int:
    from foothold import export

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        text = export.export(db, args.format, "all" if args.all else "attack")
    if args.output and args.output != "-":
        Path(args.output).write_text(text)
        console.print(f"wrote {args.output} ({args.format})")
    else:
        sys.stdout.write(text)
    return 0


def cmd_choke(args: argparse.Namespace) -> int:
    from foothold import queries

    name = "choke-edges" if args.edges else "choke-points"
    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        rows = queries.run(db, name)
    if not args.json:  # ids are for scripts; the table keeps to what a reader needs
        rows = [{k: v for k, v in r.items() if k not in ("key", "edge")} for r in rows]
    _print_rows(rows, args.json, queries.CATALOG[name].question)
    return 0


def cmd_rehearse(args: argparse.Namespace) -> int:
    import json

    from foothold.rehearse import rehearse

    if not Path(args.store).exists():
        console.print(f"[red]no store at {args.store}[/red] (run `foothold scan` first)")
        return 2
    results, unchanged = rehearse(args.store)
    if args.disagreements:
        results = [r for r in results if not r.agrees]
    if args.json:
        print(
            json.dumps(
                {"unchanged": unchanged, "rehearsals": [r.as_dict() for r in results]}, indent=2
            )
        )
        return 0 if unchanged else 1
    rows = [
        {
            "fix": r.title,
            "status": r.status,
            "cuts": "; ".join(r.cut_names),
            "routes": f"{r.routes_before} -> {r.routes_after}",
            "graph closes": ", ".join(r.graph_closed) or "-",
            "rescan closes": ", ".join(r.rescan_closed) or "-",
            "agree": "yes" if r.agrees else "no",
        }
        for r in results
    ]
    _print_rows(rows, False, "Each fix's cut rehearsed in a Relate transaction, then rolled back")
    agree = sum(r.agrees for r in results)
    over = [r for r in results if r.overclaims]
    console.print(
        f"{len(results)} fixes rehearsed on a copy of the store, each rolled back "
        f"({'all' if all(r.rolled_back for r in results) else 'NOT all'} restored); "
        f"the original store is {'unchanged' if unchanged else 'CHANGED'}."
    )
    console.print(
        f"Graph cut and rescan agree on {agree} of {len(results)}. Deleting edges alone would "
        f"accept {len(over)} {'fix' if len(over) == 1 else 'fixes'} the rescan shows do not "
        "close the route, which is why Foothold proves a fix by editing the inputs and scanning "
        "again."
    )
    for r in results:
        for note in r.notes if args.verbose else ():
            console.print(f"  [dim]{escape(r.candidate)}[/dim]: {escape(note)}")
    return 0 if unchanged else 1


def cmd_repo(args: argparse.Namespace) -> int:
    import json
    import os

    from foothold.repo_scan import RepoScanError, scan_repo, scan_workflows

    if args.path and args.ref:
        console.print("[red]--ref fetches from GitHub; give --path or --ref, not both[/red]")
        return 2
    try:
        if args.path:
            root = Path(args.path)
            wf = root / ".github" / "workflows"
            files = {
                p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
                for p in sorted(list(wf.glob("*.yml")) + list(wf.glob("*.yaml")))
            }
            result = scan_workflows(args.repo, files)
        else:
            result = scan_repo(
                args.repo,
                os.environ.get("GITHUB_TOKEN"),
                args.ref,
                check_pins=False if args.no_pin_check else None,
            )
    except RepoScanError as exc:
        console.print(f"[red]{exc.code}: {escape(exc.message)}[/red]")
        return 2
    high = result["summary"]["high"]
    if args.json:
        print(json.dumps(result, indent=2))
        return 1 if high else 0
    s = result["summary"]
    at = f" at {result['sha'][:12]}" if result.get("sha") else ""
    if result.get("ref") and not str(result.get("sha", "")).startswith(result["ref"]):
        at += f" ({result['ref']})"
    console.print(
        f"{result['repo']}{escape(at)}: {result['workflows']} workflows, {result['jobs']} jobs, "
        f"{result['graph']['nodes']} nodes and {result['graph']['relationships']} relationships "
        f"in Relate. {s['routes']} routes to what a job holds ({s['from_anyone']} from any GitHub "
        f"user); checks: {s['high']} high, {s['medium']} medium, {s['low']} low."
    )
    if s.get("unparsed"):
        console.print(
            f"[red]Incomplete: {len(s['unparsed'])} workflow file(s) could not be parsed and were "
            f"not checked: {escape(', '.join(s['unparsed']))}[/red]"
        )
    rows = [
        {
            "verdict": f["verdict"],
            "foothold": f["foothold"],
            "reaches": f["jewel"],
            "route": " -> ".join(f["route"]),
        }
        for f in result["findings"][: args.limit]
    ]
    _print_rows(rows, False, "Routes from a foothold to what a job holds")
    checks = [
        {
            "severity": c["severity"],
            "check": c["title"],
            "job": c["job"],
            "at": f"{c['file']}:{c['line']}",
            "why": c["detail"],
        }
        for c in result["checks"]
        if c["severity"] != "low"
    ][: args.limit]
    _print_rows(checks, False, "Checks")
    return 1 if high else 0


def _resolve(db, text: str, labels: tuple[str, ...] = ()) -> dict | None:
    from foothold.queries import resolve_node

    matches = resolve_node(db, text, labels)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        console.print(f"[red]no node with key or name {escape(repr(text))}[/red]")
    else:
        console.print(
            f"[red]{escape(repr(text))} matches {len(matches)} nodes;[/red] give one key:"
        )
        for m in matches:
            console.print(f"  {m['kind']:<12} {escape(m['key'])}")
    return None


def cmd_blast(args: argparse.Namespace) -> int:
    import json

    from foothold import queries
    from foothold.store import query

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        start = _resolve(db, args.node)
        if start is None:
            return 2
        rows = queries.run(db, "blast-radius", key=start["key"])
        for r in rows:
            if not r["crown_jewel"]:
                continue
            fixes = query(
                db,
                "MATCH (x:Fix {status: 'accepted'})-[:CLOSES]->(f:Finding)-[:REACHES]->"
                "(:Resource {key: $jewel}) WHERE EXISTS { (f)-[:STEP]->({key: $start}) } "
                "RETURN DISTINCT x.title AS fix ORDER BY fix",
                {"jewel": r["key"], "start": start["key"]},
            )
            r["fixes"] = [f["fix"] for f in fixes]
    if args.json:
        print(json.dumps({"start": start, "reach": queries.plain(rows)}, indent=2))
        return 0
    console.print(
        f"[bold]{escape(start['name'])}[/bold] ({start['kind']}) reaches {len(rows)} node(s)"
    )
    table = [{k: v for k, v in r.items() if k not in ("fixes", "key")} for r in rows]
    _print_rows(table, False, "Blast radius")
    for r in rows:
        if r.get("fixes"):
            console.print(f"Tested fixes that close a path to [bold]{escape(r['node'])}[/bold]:")
            for title in r["fixes"]:
                console.print(f"  - {escape(title)}")
    return 0


def cmd_reach(args: argparse.Namespace) -> int:
    import csv
    import io

    from foothold import queries

    if args.all:
        return _access_review(args)
    if not args.jewel:
        console.print("[red]give a crown jewel, or --all for every one[/red]")
        return 2
    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        jewel = _resolve(db, args.jewel, ("Resource",))
        if jewel is None:
            return 2
        rows = queries.run(db, "who-can-reach", jewel=jewel["key"])
    rows.sort(key=lambda r: (r["kind"], r["hops"], r["node"]))
    cols = ["kind", "node", "key", "hops", "routes"]
    if args.format == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows({c: r[c] for c in cols} for r in rows)
        print(buf.getvalue(), end="")
        return 0
    if args.format == "markdown":
        print(f"# Who can reach {jewel['name']}\n")
        print(f"`{jewel['key']}`: {len(rows)} node(s).\n")
        for kind in sorted({r["kind"] for r in rows}):
            print(f"## {kind}\n")
            print("| Node | Key | Hops | Routes |\n|---|---|---:|---:|")
            for r in rows:
                if r["kind"] == kind:
                    print(f"| {r['node']} | `{r['key']}` | {r['hops']} | {r['routes']} |")
            print()
        return 0
    console.print(
        f"[bold]{len(rows)}[/bold] node(s) can reach [bold]{escape(jewel['name'])}[/bold]"
    )
    for kind in sorted({r["kind"] for r in rows}):
        _print_rows([{c: r[c] for c in cols[1:]} for r in rows if r["kind"] == kind], False, kind)
    return 0


def _access_review(args: argparse.Namespace) -> int:
    from foothold import review

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        data = review.access_review(db, args.store)
    if args.format == "csv":
        text = review.to_csv(data)
    elif args.format == "markdown":
        text = review.to_markdown(data)
    else:
        for j in data["jewels"]:
            rows = [
                {k: r[k] for k in ("kind", "node", "hops", "verdict", "route")} for r in j["rows"]
            ]
            _print_rows(rows, False, j["name"])
        return 0
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        console.print(f"Wrote {escape(args.out)}")
    else:
        print(text, end="")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    import json
    import os

    store = Path(args.store).resolve()
    argv = ["-m", "foothold", "mcp", str(store)]
    if args.input:
        argv += ["--input", str(Path(args.input).resolve())]
    if args.print_config:
        config = {"mcpServers": {"foothold": {"command": sys.executable, "args": argv}}}
        print(json.dumps(config, indent=2))
        return 0
    err = Console(stderr=True)
    if not store.exists():
        err.print(f"[red]no store at {store}[/red] (run `foothold scan` first)")
        return 2
    try:
        from foothold.mcp_server import serve
    except ImportError:
        err.print("[red]the MCP server needs the optional extra:[/red] uv sync --extra mcp")
        return 2
    os.environ["DO_NOT_TRACK"] = "1"
    # stdout belongs to the MCP protocol; talk on stderr.
    err.print(f"[dim]Serving Foothold tools for {store} read-only over stdio.[/dim]")
    serve(store, args.input)
    return 0


def cmd_api(args: argparse.Namespace) -> int:
    import os

    err = Console(stderr=True)
    for path in [args.store] + ([args.history] if args.history else []):
        if not Path(path).exists():
            err.print(f"[red]no store at {escape(path)}[/red] (run `foothold scan` first)")
            return 2
    if args.input and not Path(args.input).is_dir():
        err.print(f"[red]no input folder at {escape(args.input)}[/red]")
        return 2
    try:
        from foothold.api import serve
    except ImportError:
        err.print("[red]the HTTP API needs the optional extra:[/red] uv sync --extra api")
        return 2
    os.environ["DO_NOT_TRACK"] = "1"
    err.print(
        f"[dim]Serving the Foothold API for {escape(args.store)} read-only on "
        f"http://{args.host}:{args.port}/api/v1 (MCP: /foothold/mcp)[/dim]"
    )
    serve(
        args.store,
        input_dir=args.input,
        history=args.history,
        host=args.host,
        port=args.port,
        origins=args.origin or (),
        allowed_hosts=args.allow_host or (),
        repos=_repo_service(args),
    )
    return 0


def _repo_service(args: argparse.Namespace):
    """Repository scans for `foothold api --repo-scan`; the token only from GITHUB_TOKEN."""
    import os

    if not args.repo_scan:
        return None
    import importlib.util

    if importlib.util.find_spec("foothold.repo_scan") is None:
        Console(stderr=True).print("[yellow]repository scans need foothold.repo_scan[/yellow]")
        return None
    from foothold.repo_api import RepoService

    featured = list(args.featured_repo or [])
    featured += os.environ.get("FOOTHOLD_FEATURED_REPOS", "").split()
    return RepoService(token=os.environ.get("GITHUB_TOKEN") or None, featured=tuple(featured))


def cmd_history(args: argparse.Namespace) -> int:
    import json

    from foothold import history
    from foothold.report import rows_table

    if args.history_command == "add":
        if not Path(args.scan).exists():
            console.print(f"[red]no store at {escape(args.scan)}[/red] (run `foothold scan` first)")
            return 2
        try:
            counts = history.add(args.scan, args.into, args.revision, args.at)
        except ValueError as exc:
            console.print(f"[red]{escape(str(exc))}[/red]")
            return 2
        console.print(
            f"Added {escape(args.revision)} to {escape(args.into)} "
            f"({counts['nodes']} nodes, {counts['relationships']} relationships)"
        )
        return 0
    ctx = _open_existing(args.history)
    if ctx is None:
        return 2
    with ctx as db:
        if args.finding:
            events = history.timeline(db, args.finding)
            if args.json:
                print(json.dumps({"finding": args.finding, "events": events}, indent=2))
                return 0
            if not events:
                console.print(f"[yellow]{escape(args.finding)} is in no recorded revision[/yellow]")
                return 0
            console.print(f"[bold]{escape(args.finding)}[/bold]")
            for e in events:
                console.print(f"  {e['event']} in {escape(e['revision'])} ({e['at']})")
            return 0
        revs = history.revisions(db)
    if args.json:
        print(json.dumps({"revisions": revs}, indent=2))
        return 0

    def ids(found: list[str]) -> str:
        return ", ".join(found) if len(found) <= 3 else f"{len(found)} paths"

    rows = [
        {
            "revision": r["revision"],
            "at (UTC)": r["at"][:16].replace("T", " "),
            "open paths": r["open"],
            "first seen": ids(r["opened"]),
            "closed": ids(r["closed"]),
            "reopened": ids(r["reopened"]),
        }
        for r in revs
    ]
    console.print(rows_table(rows, "Paths across revisions"))
    return 0


def cmd_view(args: argparse.Namespace) -> int:
    from foothold.view import render

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    if args.history and not Path(args.history).exists():
        console.print(f"[red]no history store at {escape(args.history)}[/red]")
        return 2
    with ctx as db:
        if args.history:
            from foothold.store import open_store

            with open_store(args.history, readonly=True) as hdb:
                html = render(db, args.store, history_db=hdb, live=args.live)
        else:
            html = render(db, args.store, live=args.live)
    out = Path(args.out or Path(args.store).with_suffix(".html").name)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    console.print(f"Wrote {out} ({len(html) // 1024} KB); open it in any browser.")
    return 0


def cmd_explore(args: argparse.Namespace) -> int:
    from foothold.explore import render

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    try:
        with ctx as db:
            html = render(db, args.endpoint, viewer=args.viewer)
    except ValueError as exc:
        console.print(f"[red]--endpoint: {escape(str(exc))}[/red]")
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    console.print(f"Wrote {out}; its queries go to {escape(args.endpoint)}.")
    return 0


def cmd_fleet(args: argparse.Namespace) -> int:
    import json

    from foothold import fleet

    try:
        if args.fleet_command == "init":
            fleet.initialize()
            console.print("Foothold fleet constraints are ready.")
            return 0
        if args.fleet_command == "page":
            return _fleet_page(args, fleet)
        if args.fleet_command == "list":
            output = fleet.list_snapshots(args.project)
        else:
            ctx = _open_existing(args.store)
            if ctx is None:
                return 2
            with ctx as db:
                output = fleet.summarize(db, args.project, args.revision)
            if not args.dry_run:
                fleet.publish(output)
    except fleet.FleetError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2))
    return 0


def _fleet_page(args: argparse.Namespace, fleet) -> int:
    import json
    from datetime import UTC, datetime

    from foothold.fleet_page import render

    if args.source:
        try:
            snapshots = json.loads(Path(args.source).read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Cannot read {args.source}: {exc}", file=sys.stderr)
            return 2
        if args.project:
            snapshots = [s for s in snapshots if s.get("project") == args.project]
    else:
        snapshots = fleet.list_snapshots(args.project)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(snapshots, generated_at=stamp))
    console.print(f"Wrote {out} ({len(snapshots)} snapshots)")
    return 0


def cmd_import_terraform(args: argparse.Namespace) -> int:
    import json

    from foothold.importers.terraform import (
        TerraformError,
        convert,
        overlay,
        overlay_inventory,
    )

    try:
        doc = json.loads(Path(args.plan).read_text())
        result = convert(doc, args.account)
    except (OSError, json.JSONDecodeError, TerraformError) as exc:
        console.print(f"[red]cannot read {args.plan}:[/red] {exc}")
        return 2
    authz, inventory = result.authz, dict(result.inventory)
    if args.over:
        base = json.loads(Path(args.over).read_text())
        authz = overlay(base, result)
        res_path = Path(args.over).with_name("resources.json")
        if res_path.exists():
            inventory = overlay_inventory(json.loads(res_path.read_text()), result)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(authz, indent=2) + "\n")
    if inventory:
        inv_path = out.with_name("resources.json")
        current = json.loads(inv_path.read_text()) if inv_path.exists() else {}
        current.update(inventory)
        inv_path.write_text(json.dumps(current, indent=2) + "\n")
    counts = ", ".join(
        f"{len(authz.get(k) or [])} {label}"
        for k, label in (
            ("UserDetailList", "users"),
            ("RoleDetailList", "roles"),
            ("GroupDetailList", "groups"),
            ("Policies", "policies"),
        )
    )
    console.print(f"Wrote {out}: {counts}")
    if result.deleted:
        console.print(f"Removed {len(result.deleted)} deleted by the plan")
    for note in result.notes:
        console.print(f"[yellow]note:[/yellow] {note}")
    return 0


def cmd_import_aws(args: argparse.Namespace) -> int:
    import json

    from foothold.importers.aws_cli import AwsCliError, collect, merge

    docs = []
    try:
        for name in args.files:
            docs.append((Path(name).name, json.loads(Path(name).read_text())))
        collected = collect(docs, args.account, args.region)
    except (OSError, json.JSONDecodeError, AwsCliError) as exc:
        console.print(f"[red]cannot import:[/red] {exc}")
        return 2
    out = Path(args.out)
    base = json.loads(out.read_text()) if out.exists() else {}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merge(base, collected), indent=2) + "\n")
    for line in collected.read:
        console.print(f"  {line}")
    kinds = ", ".join(f"{len(v)} {k}" for k, v in sorted(collected.inventory.items()))
    console.print(f"Wrote {out}: {kinds or 'nothing collected'}")
    if collected.policies:
        pout = (
            Path(args.policies_out)
            if args.policies_out
            else out.with_name("resource-policies.json")
        )
        pbase = json.loads(pout.read_text()) if pout.exists() else {}
        pout.write_text(
            json.dumps({**pbase, **collected.policies}, indent=2, sort_keys=True) + "\n"
        )
        console.print(f"Wrote {pout}: {len(collected.policies)} resource policies")
    for note in collected.notes:
        console.print(f"[yellow]note:[/yellow] {note}")
    if collected.ssm_online is None and collected.inventory.get("ec2_instances"):
        console.print(
            "[yellow]note:[/yellow] no `aws ssm describe-instance-information` output; "
            "SSM techniques on these instances stay unknown"
        )
    return 0


def cmd_meetings(args: argparse.Namespace) -> int:
    import json

    from foothold import meetings

    if args.meetings_command == "link":
        if not Path(args.store).exists():
            console.print(
                f"[red]no store at {escape(args.store)}[/red] (run `foothold scan` first)"
            )
            return 2
        ms = meetings.load(args.folder)
        if not ms:
            console.print(f"[red]no transcripts (*.json) in {escape(args.folder)}[/red]")
            return 2
        counts = meetings.write(args.store, ms, args.out)
        contradictions = sum(1 for m in ms for u in m.utterances if u.contradicts)
        console.print(
            f"wrote {escape(args.out)}: {counts['meetings']} meetings, {counts['utterances']} "
            f"sentences, {counts['mentions']} links to the graph; {contradictions} "
            f"sentence{'' if contradictions == 1 else 's'} the scan contradicts "
            "(see `foothold pulse`)"
        )
        return 0
    if args.meetings_command == "transcribe":
        from foothold import sarvam

        utterances = []
        for i, clip in enumerate(args.clips):
            speaker = args.speaker[i] if i < len(args.speaker) else f"Speaker {i + 1}"
            try:
                got = sarvam.speech_to_text(Path(clip).read_bytes(), clip)
            except sarvam.SarvamError as exc:
                console.print(f"[red]{escape(str(exc))}[/red]")
                return 2
            utterances.append({"speaker": speaker, "start": "", "text": got["transcript"]})
        doc = {
            "title": args.title,
            "date": args.date,
            "language": args.language,
            "attendees": sorted({u["speaker"] for u in utterances}),
            "utterances": utterances,
        }
        text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            console.print(f"wrote {escape(args.out)}: {len(utterances)} sentences")
        else:
            print(text, end="")
        return 0
    # show
    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        ms = meetings.load(args.folder)
        meetings.link(db, ms)
    if args.json:
        print(json.dumps(meetings.as_json(ms, args.store), indent=2, ensure_ascii=False))
        return 0
    for m in ms:
        console.print(f"[bold]{escape(m.title)}[/bold] {m.date} ({escape(m.language)})")
        for u in m.utterances:
            names = ", ".join(n["name"] for n in u.mentions)
            flag = ""
            if u.contradicts:
                flag = f" [red]contradicted by {', '.join(u.contradicts)}[/red]"
            elif u.accepts:
                flag = f" [yellow]accepts {', '.join(u.accepts)}[/yellow]"
            console.print(
                f"  {u.start} {escape(u.speaker)}: {escape(u.text)}"
                + (f"\n      [dim]names {escape(names)}[/dim]" if names else "")
                + flag
            )
    return 0


def cmd_pulse(args: argparse.Namespace) -> int:
    import json

    from foothold import pulse
    from foothold.store import query

    ctx = _open_existing(args.store)
    if ctx is None:
        return 2
    with ctx as db:
        if not query(db, "MATCH (m:Meeting) RETURN m.key AS k LIMIT 1"):
            console.print(
                "[red]this store has no meetings[/red] (run `foothold meetings link` first)"
            )
            return 2
        data = pulse.as_json(db, args.store, args.as_of)
    items = [r for r in data["risks"] if not args.category or r["category"] == args.category]
    if args.json:
        data["risks"] = items
        print(json.dumps(data, indent=2, ensure_ascii=False))
    elif args.markdown:
        print(pulse.markdown(items, args.store), end="")
    else:
        for r in items:
            colour = {"high": "red", "medium": "yellow", "low": "dim"}[r["severity"]]
            console.print(f"[{colour}]{r['severity'].upper():6}[/{colour}] {escape(r['title'])}")
            console.print(f"       [dim]{escape(r['reason'])}[/dim]")
        console.print(f"{len(items)} risk{'' if len(items) == 1 else 's'}")
    return 1 if any(r["severity"] == "high" for r in items) else 0


def cmd_speak(args: argparse.Namespace) -> int:
    import base64

    from foothold import sarvam

    text = args.text if args.text != "-" else sys.stdin.read()
    try:
        got = sarvam.speak(text, args.language)
    except (sarvam.SarvamError, ValueError) as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        return 2
    Path(args.out).write_bytes(base64.b64decode(got["audio"]))
    console.print(f"wrote {escape(args.out)} ({sarvam.LANGUAGES[args.language]})")
    if args.language != "en-IN":
        console.print(escape(got["text"]))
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
    out = paths.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true", help="print JSON")
    out.add_argument(
        "--sarif",
        metavar="FILE",
        help="write SARIF 2.1.0 for GitHub code scanning ('-' for stdout)",
    )
    paths.add_argument(
        "--uri-base",
        help="prefix for file paths in SARIF, so they are relative to the repository root",
    )
    paths.set_defaults(func=cmd_paths)

    why = sub.add_parser("why", help="show the evidence for every hop of one path")
    why.add_argument("store", help="Relate store written by `foothold scan`")
    why.add_argument("finding", help="finding ID, for example F-1a2b3c")
    why.set_defaults(func=cmd_why)

    q = sub.add_parser("query", help="run a named or raw read-only Cypher query on a scan")
    q.add_argument("store", help="Relate store written by `foothold scan`")
    q.add_argument("cypher", nargs="?", help="a read-only Cypher query")
    q.add_argument("--list", action="store_true", help="list the named queries")
    q.add_argument("--name", help="run the named query NAME")
    q.add_argument(
        "--param", action="append", metavar="KEY=VALUE", help="query parameter (repeatable)"
    )
    q.add_argument("--json", action="store_true", help="print JSON")
    q.set_defaults(func=cmd_query)

    check = sub.add_parser(
        "check", help="check guardrail policies, each a read-only Cypher query, against a scan"
    )
    check.add_argument(
        "store", help="store written by `foothold scan`, or an input folder to scan first"
    )
    check.add_argument(
        "--policy",
        action="append",
        metavar="FILE",
        help="YAML file with a policies: list (repeatable); an input folder's foothold.yml "
        "is read too",
    )
    check.add_argument("--only", action="append", metavar="ID", help="run only these policies")
    check.add_argument(
        "--no-built-in", action="store_true", help="skip Foothold's built-in policies"
    )
    check.add_argument(
        "--fail-on",
        choices=["high", "medium", "low", "never"],
        default="high",
        help="exit 1 when a policy at or above this severity fails (default: high)",
    )
    check.add_argument("--list", action="store_true", help="list the policies and exit")
    check.add_argument("--json", action="store_true", help="print JSON")
    check.add_argument("--markdown", action="store_true", help="print Markdown")
    check.add_argument("--markdown-out", metavar="FILE", help="also write Markdown to FILE")
    check.add_argument("--sarif", metavar="FILE", help="also write violations as SARIF 2.1.0")
    check.add_argument("--uri-base", help="prefix for SARIF file paths, e.g. infra/foothold/")
    check.set_defaults(func=cmd_check)
    exp = sub.add_parser(
        "export", help="write the graph for BloodHound (OpenGraph), Gephi (GraphML) or Neo4j"
    )
    exp.add_argument("store", help="Relate store written by `foothold scan`")
    exp.add_argument(
        "--format",
        choices=["opengraph", "graphml", "cypher"],
        default="opengraph",
        help="opengraph (BloodHound), graphml, or a Cypher script (default: opengraph)",
    )
    exp.add_argument("-o", "--output", help="file to write (default: standard output)")
    exp.add_argument(
        "--all", action="store_true", help="include findings, fixes and evidence nodes too"
    )
    exp.set_defaults(func=cmd_export)

    choke = sub.add_parser("choke", help="nodes (or facts) that the most routes pass through")
    choke.add_argument("store", help="Relate store written by `foothold scan`")
    choke.add_argument("--edges", action="store_true", help="rank single facts instead of nodes")
    choke.add_argument("--json", action="store_true", help="print JSON")
    choke.set_defaults(func=cmd_choke)

    rehearse = sub.add_parser(
        "rehearse",
        help="rehearse each tested fix's cut in a Relate transaction and compare with the rescan",
    )
    rehearse.add_argument("store", help="scan store (.rl); a temporary copy is used")
    rehearse.add_argument("--json", action="store_true", help="print JSON")
    rehearse.add_argument(
        "--disagreements", action="store_true", help="only fixes where the two disagree"
    )
    rehearse.add_argument("-v", "--verbose", action="store_true", help="explain each disagreement")
    rehearse.set_defaults(func=cmd_rehearse)

    repo = sub.add_parser(
        "repo",
        help="scan one public GitHub repository's workflows: who reaches its secrets and tokens",
    )
    repo.add_argument("repo", help="owner/name")
    repo.add_argument(
        "--path", help="scan a local checkout instead of fetching from GitHub (GITHUB_TOKEN used)"
    )
    repo.add_argument(
        "--ref",
        help="scan the workflows at this commit SHA, tag or branch instead of the default "
        "branch head (for example a commit from before an incident)",
    )
    repo.add_argument(
        "--no-pin-check",
        action="store_true",
        help="skip the impostor-commit check of SHA-pinned actions (on with GITHUB_TOKEN)",
    )
    repo.add_argument("--json", action="store_true", help="print JSON")
    repo.add_argument("--limit", type=int, default=25, help="rows per table (default 25)")
    repo.set_defaults(func=cmd_repo)

    blast = sub.add_parser("blast", help="everything one identity, credential, job or role reaches")
    blast.add_argument("store", help="Relate store written by `foothold scan`")
    blast.add_argument("node", help="node key or name, for example sam-github or gha-preview")
    blast.add_argument("--json", action="store_true", help="print JSON")
    blast.set_defaults(func=cmd_blast)

    reach = sub.add_parser("reach", help="who and what can reach one crown jewel")
    reach.add_argument("store", help="Relate store written by `foothold scan`")
    reach.add_argument("jewel", nargs="?", help="crown jewel name or ARN")
    reach.add_argument(
        "--all", action="store_true", help="every crown jewel: an access review with routes"
    )
    reach.add_argument(
        "--format", choices=["table", "markdown", "csv"], default="table", help="output format"
    )
    reach.add_argument("-o", "--out", help="with --all: write the review to this file")
    reach.set_defaults(func=cmd_reach)

    diff = sub.add_parser("diff", help="paths a change opens or closes, and flows it breaks")
    diff.add_argument("base", help="store or input folder before the change")
    diff.add_argument("head", help="store or input folder after the change")
    fmt = diff.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="print JSON")
    fmt.add_argument("--markdown", action="store_true", help="print a pull request comment")
    diff.add_argument("--markdown-out", metavar="FILE", help="also write the Markdown report")
    diff.add_argument(
        "--suggest-fixes",
        action="store_true",
        help="test fixes for each opened path on the head inputs and add them to the Markdown",
    )
    diff.add_argument(
        "--fail-on-scope-loss",
        action="store_true",
        help="exit 1 if scan scope is lost or cannot be compared",
    )
    diff.add_argument(
        "--fail-on-new",
        action="store_true",
        help="exit 1 if a path opens or gets stronger, an intended flow breaks, an "
        "exception no longer applies, or a declaration is narrowed with configuration",
    )
    diff.add_argument(
        "--history",
        metavar="STORE",
        help="history store from `foothold history add`: mark opened paths it saw closed",
    )
    diff.set_defaults(func=cmd_diff)

    fix = sub.add_parser("fix", help="test candidate fixes for a path and pick the best")
    fix.add_argument("input", help="folder containing foothold.yml")
    fix.add_argument("finding", nargs="?", help="finding ID, for example F-1a2b3c")
    fix.add_argument("--all", action="store_true", help="find the best fix for every path")
    fix.add_argument(
        "--plan",
        action="store_true",
        help="tested patches picked greedily to close every path, verified as one change",
    )
    fix.add_argument("--patch-dir", help="with --plan: write one patch per step and plan.patch")
    fix.add_argument("--store", help="store to record results in (default: scans/<name>.rl)")
    fix.add_argument("--patch", help="write the best fix as a patch file")
    fix.add_argument("--json", action="store_true", help="print JSON")
    fix.add_argument(
        "--resolve-shas",
        action="store_true",
        help="look up commit SHAs for unpinned actions with git ls-remote (network)",
    )
    fix.add_argument("--max-steps", type=int, default=3, help="edits in a combined fix")
    fix.add_argument(
        "--agent",
        action="store_true",
        help="ask a model to choose and explain (see --provider); the verifier keeps the last word",
    )
    fix.add_argument(
        "--provider",
        default="claude",
        choices=["claude", "sarvam"],
        help="model provider for --agent: claude (agent extra, ANTHROPIC_API_KEY) or "
        "sarvam (SARVAM_API_KEY)",
    )
    fix.add_argument("--model", help="model for --agent (default: claude-opus-5-5, or sarvam-105b)")
    fix.add_argument(
        "--effort",
        default="high",
        choices=["low", "medium", "high", "xhigh", "max"],
        help="effort for --agent with Claude",
    )
    fix.set_defaults(func=cmd_fix)

    imp = sub.add_parser("import", help="turn another tool's output into Foothold inputs")
    imp_sub = imp.add_subparsers(dest="source", metavar="<source>", required=True)
    tf = imp_sub.add_parser(
        "terraform", help="IAM from `terraform show -json` (plan or state) to aws/authz.json"
    )
    tf.add_argument("plan", help="JSON written by `terraform show -json`")
    tf.add_argument("--account", required=True, help="AWS account ID the plan applies to")
    tf.add_argument(
        "--over",
        help="existing authz.json to apply the plan to (the account after the change)",
    )
    tf.add_argument("-o", "--out", required=True, help="authz.json to write")
    tf.set_defaults(func=cmd_import_terraform)
    awscli = imp_sub.add_parser(
        "aws", help="resources that run as a role, from saved AWS CLI output, to resources.json"
    )
    awscli.add_argument("files", nargs="+", help="JSON printed by read-only AWS CLI commands")
    awscli.add_argument("--account", required=True, help="AWS account ID the output is from")
    awscli.add_argument(
        "--region", default="us-east-1", help="region for ARNs the output leaves out"
    )
    awscli.add_argument(
        "-o", "--out", required=True, help="resources.json to write; other keys are kept"
    )
    awscli.add_argument(
        "--policies-out",
        help="resource-policies.json to write bucket and secret policies to (default: next to -o)",
    )
    awscli.set_defaults(func=cmd_import_aws)

    hist = sub.add_parser("history", help="findings across revisions in a history store")
    hist_sub = hist.add_subparsers(dest="history_command", required=True)
    h_add = hist_sub.add_parser("add", help="record one scan as a revision")
    h_add.add_argument("scan", help="Relate store written by `foothold scan`")
    h_add.add_argument("--into", required=True, help="history store to add to (created if new)")
    h_add.add_argument("--revision", required=True, help="revision name, for example a commit")
    h_add.add_argument("--at", help="time of the revision, ISO 8601 with a zone (default: scan)")
    h_show = hist_sub.add_parser("show", help="revisions, or one finding's events")
    h_show.add_argument("history", help="history store written by `foothold history add`")
    h_show.add_argument("--finding", help="show when this finding was first seen, closed, reopened")
    h_show.add_argument("--json", action="store_true", help="print JSON")
    hist.set_defaults(func=cmd_history)

    meet = sub.add_parser("meetings", help="security calls linked to the graph")
    meet_sub = meet.add_subparsers(dest="meetings_command", required=True)
    m_link = meet_sub.add_parser("link", help="add call transcripts to a copy of a scan's store")
    m_link.add_argument("store", help="Relate store written by `foothold scan`")
    m_link.add_argument("folder", help="folder of transcripts (*.json)")
    m_link.add_argument("--out", required=True, help="store to write (a copy plus the meetings)")
    m_show = meet_sub.add_parser("show", help="each sentence with the graph nodes it names")
    m_show.add_argument("store", help="Relate store written by `foothold scan`")
    m_show.add_argument("folder", help="folder of transcripts (*.json)")
    m_show.add_argument("--json", action="store_true", help="print JSON")
    m_tr = meet_sub.add_parser(
        "transcribe", help="turn recorded clips into a transcript with Sarvam (SARVAM_API_KEY)"
    )
    m_tr.add_argument("clips", nargs="+", help="audio clips in order, at most 30 seconds each")
    m_tr.add_argument(
        "--speaker", action="append", default=[], help="speaker of each clip, in order"
    )
    m_tr.add_argument("--title", required=True)
    m_tr.add_argument("--date", required=True, help="YYYY-MM-DD")
    m_tr.add_argument("--language", default="Hinglish (Hindi and English, code-mixed)")
    m_tr.add_argument("-o", "--out", help="transcript JSON to write (default: print)")
    meet.set_defaults(func=cmd_meetings)

    pul = sub.add_parser("pulse", help="what calls said about access, checked against the scan")
    pul.add_argument("store", help="store written by `foothold meetings link`")
    pul.add_argument(
        "--category",
        choices=["contradiction", "unrecorded_acceptance", "expiring", "undiscussed"],
        help="only this kind of risk",
    )
    pul.add_argument("--as-of", help="date for expiry windows (default: the latest meeting)")
    pul.add_argument("--json", action="store_true", help="print JSON")
    pul.add_argument("--markdown", action="store_true", help="print a review brief")
    pul.set_defaults(func=cmd_pulse)

    spk = sub.add_parser("speak", help="read text aloud in an Indian language with Sarvam")
    spk.add_argument("text", help="English text, or - for stdin")
    spk.add_argument("--language", default="hi-IN", help="hi-IN, ta-IN, te-IN, bn-IN, en-IN, ...")
    spk.add_argument("-o", "--out", default="foothold.mp3", help="MP3 file to write")
    spk.set_defaults(func=cmd_speak)

    view = sub.add_parser("view", help="write a scan as one self-contained HTML page")
    view.add_argument("store", help="Relate store written by `foothold scan`")
    view.add_argument("-o", "--out", help="HTML file to write (default: <store name>.html)")
    view.add_argument("--history", help="history store: first-seen revisions and a trend line")
    view.add_argument("--live", help="link the Queries tab to this page (see `foothold explore`)")
    view.set_defaults(func=cmd_view)

    explore = sub.add_parser(
        "explore", help="write a page that runs Cypher against a hosted read-only endpoint"
    )
    explore.add_argument("store", help="store the page takes its named queries' parameters from")
    explore.add_argument(
        "--endpoint", required=True, help="base URL of `relate serve --http` (deploy/query)"
    )
    explore.add_argument("--viewer", help="link back to the viewer page at this address")
    explore.add_argument("-o", "--out", default="explore.html", help="HTML file to write")
    explore.set_defaults(func=cmd_explore)

    fleet = sub.add_parser("fleet", help="share aggregate scan summaries with Neo4j")
    fleet_sub = fleet.add_subparsers(dest="fleet_command", required=True)
    fleet_sub.add_parser("init", help="install fleet constraints in the target database")
    publish = fleet_sub.add_parser("publish", help="publish counts for one scan revision")
    publish.add_argument("store", help="Relate store written by foothold scan")
    publish.add_argument("--project", required=True, help="project alias to publish")
    publish.add_argument("--revision", required=True, help="commit SHA or revision identifier")
    publish.add_argument("--dry-run", action="store_true", help="print the payload offline")
    listing = fleet_sub.add_parser("list", help="show up to 50 published scan summaries")
    listing.add_argument("--project", help="only show summaries for this project alias")
    page = fleet_sub.add_parser("page", help="write published summaries as a static HTML page")
    page.add_argument("--project", help="only show summaries for this project alias")
    page.add_argument(
        "--from",
        dest="source",
        help="read snapshots from a `fleet list` JSON file instead of Neo4j",
    )
    page.add_argument("-o", "--out", default="fleet.html", help="HTML file to write")
    fleet.set_defaults(func=cmd_fleet)

    gate = sub.add_parser(
        "gate", help="check a coding agent's edit before it is made (pre-tool hook)"
    )
    gate.add_argument("input", help="input folder with foothold.yml")
    gate.add_argument(
        "--print-config",
        action="store_true",
        help="print the agent's hook settings for this folder and exit",
    )
    gate.add_argument(
        "--agent",
        default="claude",
        choices=["claude", "codex", "gemini", "cursor", "copilot"],
        help="which coding agent sends the event (cursor and copilot: not supported yet)",
    )
    gate.set_defaults(func=cmd_gate)

    mcp = sub.add_parser("mcp", help="serve Foothold's own read-only tools over MCP (stdio)")
    mcp.add_argument("store", help="Relate store written by `foothold scan`")
    mcp.add_argument(
        "--input", help="input folder the store was scanned from; adds the check_edit tool"
    )
    mcp.add_argument(
        "--print-config", action="store_true", help="print an MCP client config and exit"
    )
    mcp.set_defaults(func=cmd_mcp)

    api = sub.add_parser("api", help="serve a scan read-only as a JSON HTTP API")
    api.add_argument("store", help="Relate store written by `foothold scan`")
    api.add_argument("--history", help="history store from `foothold history add`")
    api.add_argument(
        "--input",
        help="input folder the store was scanned from; adds the edit and patch checks",
    )
    api.add_argument("--host", default="127.0.0.1", help="address to listen on")
    api.add_argument("--port", type=int, default=8000, help="port to listen on")
    api.add_argument(
        "--origin",
        action="append",
        help="browser origin allowed to call the API (repeatable; default: none)",
    )
    api.add_argument(
        "--allow-host",
        action="append",
        help="Host header the server answers besides 127.0.0.1 and localhost (repeatable; "
        "'*' answers any)",
    )
    api.add_argument(
        "--repo-scan",
        action="store_true",
        help="also scan public GitHub repositories at /api/v1/scan-repo (calls api.github.com; "
        "token from GITHUB_TOKEN)",
    )
    api.add_argument(
        "--featured-repo",
        action="append",
        help="owner/name listed at /api/v1/repos (repeatable; also FOOTHOLD_FEATURED_REPOS)",
    )
    api.set_defaults(func=cmd_api)

    serve = sub.add_parser("serve", help="serve a scan read-only over MCP for coding agents")
    serve.add_argument("store", help="Relate store written by `foothold scan`")
    serve.add_argument(
        "--mcp-port", type=int, help="serve MCP over HTTP on this port (default: stdio)"
    )
    serve.add_argument("--http", type=int, help="also serve Relate's HTTP query API on this port")
    serve.add_argument(
        "--print-config", action="store_true", help="print an MCP client config and exit"
    )
    serve.set_defaults(func=cmd_serve)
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
