"""Run zizmor over the repository census and ask which of its findings sit on a Foothold route.

    GITHUB_TOKEN=... uv run python scripts/compare_flat_scanner.py

zizmor lints one workflow file at a time. Foothold joins the jobs, actions, tokens and secrets of
a repository into one graph and reports routes from an outside party to a credential. This
script reads the census in web/public/data/repos (each repository at the commit it was scanned
at), fetches the same workflow files, runs zizmor in offline mode on them, and places every
zizmor finding in one of three groups:

- on a route: the finding's job is a hop on a Foothold route in that repository;
- same file: the file holds a route, but the finding's job is not on it (or has no job);
- off route: no Foothold route passes through the file.

It also counts the Foothold routes whose jobs zizmor says nothing about. Writes
eval/flat-scanner.json; eval/README.md describes the result. zizmor runs offline so the result
does not depend on the GitHub API: its online audits (known-vulnerable-actions,
impostor-commit, ref-confusion and others) are not part of the count.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from foothold.repo_scan import RepoScanError, fetch_workflows

ROOT = Path(__file__).resolve().parent.parent
CENSUS = ROOT / "web" / "public" / "data" / "repos"
OUT = ROOT / "eval" / "flat-scanner.json"
ZIZMOR = "zizmor@1.33.1"
SEVERITIES = ["High", "Medium", "Low", "Informational", "Unknown"]


def _route_jobs(result: dict) -> tuple[set[tuple[str, str]], set[str], list[dict]]:
    """(file name, job) pairs on routes, files on routes, and one row per route."""
    jobs: set[tuple[str, str]] = set()
    files: set[str] = set()
    routes = []
    for f in result.get("findings", []):
        hops = []
        for node in f.get("route", []):
            if "#" in node and node.split("#", 1)[0].endswith((".yml", ".yaml")):
                name, job = node.split("#", 1)
                hops.append((name, job))
        jobs.update(hops)
        files.update(name for name, _ in hops)
        for ev in f.get("evidence", []):
            if ev.get("file"):
                files.add(Path(ev["file"]).name)
        routes.append({"id": f.get("id"), "jobs": hops, "verdict": f.get("verdict")})
    return jobs, files, routes


def _primary(finding: dict) -> tuple[str, str | None]:
    """The workflow file name and job of a zizmor finding's primary location."""
    locs = finding.get("locations") or []
    loc = next(
        (x for x in locs if x["symbolic"].get("kind") == "Primary"), locs[0] if locs else None
    )
    if loc is None:
        return "", None
    key = loc["symbolic"]["key"]
    path = (key.get("Local") or key.get("Remote") or {}).get("verbatim_path") or ""
    parts = [p.get("Key") for p in loc["symbolic"].get("route", {}).get("route", [])]
    job = parts[1] if len(parts) > 1 and parts[0] == "jobs" else None
    return Path(path).name, job


def _zizmor(files: dict[str, str]) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        for path, text in files.items():
            dest = Path(tmp) / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)
        wf = Path(tmp) / ".github" / "workflows"
        if not wf.is_dir():
            return []
        proc = subprocess.run(
            ["uvx", ZIZMOR, "--offline", "--format", "json", "--no-progress", str(wf)],
            capture_output=True,
            text=True,
            check=False,
        )
        # zizmor exits 1 on a failed run, 10 and up when it found something.
        if proc.returncode not in (0, 10, 11, 12, 13, 14) or not proc.stdout.strip():
            raise RuntimeError(f"zizmor failed ({proc.returncode}): {proc.stderr.strip()[:300]}")
        return json.loads(proc.stdout)


def compare(result: dict, findings: list[dict]) -> dict:
    jobs, files, routes = _route_jobs(result)
    groups: Counter = Counter()
    by_audit: dict[str, Counter] = {}
    flagged_jobs: set[tuple[str, str]] = set()
    rows = []
    for z in findings:
        name, job = _primary(z)
        sev = z.get("determinations", {}).get("severity", "Unknown")
        if job and (name, job) in jobs:
            group = "on_route"
        elif name in files:
            group = "same_file"
        else:
            group = "off_route"
        if job:
            flagged_jobs.add((name, job))
        groups[group] += 1
        by_audit.setdefault(z["ident"], Counter())[group] += 1
        rows.append(
            {"audit": z["ident"], "severity": sev, "file": name, "job": job, "group": group}
        )
    unseen = [r for r in routes if r["jobs"] and not any(j in flagged_jobs for j in r["jobs"])]
    return {
        "zizmor": len(findings),
        "groups": dict(groups),
        "by_audit": {k: dict(v) for k, v in sorted(by_audit.items())},
        "severity": dict(Counter(r["severity"] for r in rows)),
        "on_route_severity": dict(Counter(r["severity"] for r in rows if r["group"] == "on_route")),
        "routes": len(routes),
        "routes_zizmor_silent": len(unseen),
        "silent_route_ids": [r["id"] for r in unseen],
        "findings": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", help="one repository name, for a quick check")
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    index = json.loads((CENSUS / "index.json").read_text())
    per_repo = {}
    for meta in index["repos"]:
        if args.only and meta["name"] != args.only:
            continue
        result = json.loads((CENSUS / f"{meta['name']}.json").read_text())
        try:
            fetched = fetch_workflows(meta["repo"], token, ref=meta["sha"])
        except RepoScanError as exc:
            print(f"{meta['repo']}: skipped ({exc})", file=sys.stderr)
            continue
        row = compare(result, _zizmor(fetched["files"]))
        row["sha"] = meta["sha"]
        per_repo[meta["repo"]] = row
        print(
            f"{meta['repo']}: zizmor {row['zizmor']},"
            f" on a route {row['groups'].get('on_route', 0)}, routes {row['routes']}"
            f" (zizmor silent on {row['routes_zizmor_silent']})",
            file=sys.stderr,
        )

    total = Counter()
    sev_all, sev_on = Counter(), Counter()
    audits: dict[str, Counter] = {}
    for row in per_repo.values():
        total["zizmor"] += row["zizmor"]
        total["routes"] += row["routes"]
        total["routes_zizmor_silent"] += row["routes_zizmor_silent"]
        for g, n in row["groups"].items():
            total[g] += n
        sev_all.update(row["severity"])
        sev_on.update(row["on_route_severity"])
        for a, c in row["by_audit"].items():
            audits.setdefault(a, Counter()).update(c)
    summary = {
        "tool": ZIZMOR,
        "mode": "offline",
        "repositories": len(per_repo),
        "repositories_with_routes": sum(1 for r in per_repo.values() if r["routes"]),
        "zizmor_findings": total["zizmor"],
        "on_route": total["on_route"],
        "same_file": total["same_file"],
        "off_route": total["off_route"],
        "severity": {s: sev_all[s] for s in SEVERITIES if sev_all[s]},
        "on_route_severity": {s: sev_on[s] for s in SEVERITIES if sev_on[s]},
        "routes": total["routes"],
        "routes_zizmor_silent": total["routes_zizmor_silent"],
        "by_audit": {
            a: {"total": sum(c.values()), **dict(c)}
            for a, c in sorted(audits.items(), key=lambda kv: -sum(kv[1].values()))
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"summary": summary, "repositories": dict(sorted(per_repo.items()))}
    args.out.write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
