"""Backtest `foothold repo` on real repositories at commits from before the tj-actions attack.

    GITHUB_TOKEN=$(gh auth token) uv run python scripts/run_backtests.py

Needs the network: it reads api.github.com only, through foothold.repo_scan (the same fetch as
`foothold repo --ref`). GITHUB_TOKEN is needed in practice, because each scan makes one request per
workflow file and the unauthenticated rate limit is 60 requests an hour. Writes
eval/backtests/tj-actions.json (or --out): for each repository, the scan at its last commit from
before 2025-03-14, reduced to what concerns tj-actions/changed-files. It does not scan the
repositories as they are today: the backtest is about the files before the attack, and the
current state of other people's repositories is theirs to report. The README next to it
explains the cases and the limits.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from foothold import __version__
from foothold.repo_scan import API, TIMEOUT, RepoScanError, _get, scan_repo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval" / "backtests" / "tj-actions.json"
ACTION = "tj-actions/changed-files"
FOOTHOLD = f"Maintainer of {ACTION}"

INCIDENT = {
    "name": "tj-actions/changed-files tag compromise",
    "cve": "CVE-2025-30066",
    "tags_repointed": "2025-03-14T16:57:00Z (Unit 42 timeline)",
    "sources": [
        "https://unit42.paloaltonetworks.com/github-actions-supply-chain-attack/",
        "https://nvd.nist.gov/vuln/detail/CVE-2025-30066",
        "https://www.cisa.gov/news-events/alerts/2025/03/18/supply-chain-compromise-third-party-github-action-cve-2025-30066",
    ],
}

# Real public repositories and the last commit on their default branch before 2025-03-14.
CASES = [
    {
        "repo": "coinbase/agentkit",
        "before": "89de6bbde3654edb1dc9a14a73efdef678b06f3e",
        "why": "the first target named by Unit 42: its changelog workflow ran the malicious "
        "version on 2025-03-14 at 15:10 UTC and leaked a GITHUB_TOKEN with write access",
    },
    {
        "repo": "griptape-ai/griptape",
        "before": "e34903a2b4ab9f7ca2d9e18f080c8de347d68760",
        "why": "a push-to-main job that reads 95 repository secrets and runs "
        "tj-actions/changed-files@v45",
    },
    {
        "repo": "GSA/inventory-app",
        "before": "0cc034cb6643ccd67a2fcc4e0df35db856676791",
        "why": "two deployment jobs (staging, production) that run tj-actions/changed-files@v45 "
        "and then pass Cloud Foundry credentials to a later step",
    },
]


def _commit_date(repo: str, sha: str, token: str | None) -> str:
    commit = _get(f"{API}/repos/{repo}/git/commits/{sha}", token, time.monotonic() + TIMEOUT)
    return (commit.get("committer") or {}).get("date", "")


def summarize(result: dict) -> dict:
    """The parts of a `foothold repo` result that concern ACTION: the steps that use it, the
    routes from its maintainer, and the checks on the jobs that run it."""
    uses = [
        {
            "job": c["job"],
            "file": c["file"],
            "line": c["line"],
            "uses": c["detail"].split(":", 1)[0],
        }
        for c in result["checks"]
        if c["id"] == "known-compromised-action" and c["detail"].startswith(ACTION + "@")
    ]
    jobs = {u["job"] for u in uses}
    checks = [
        c
        for c in result["checks"]
        if c["job"] in jobs
        and (ACTION in c["detail"] or c["id"] in ("no-permissions", "excessive-permissions"))
    ]
    found = [f for f in result["findings"] if f["foothold"] == FOOTHOLD]
    # One row per (foothold, crown jewel); a job holding 40 secrets gives 40 rows that differ
    # only in the last node, so keep the full route and evidence for the first few.
    examples = [
        {
            "verdict": f["verdict"],
            "hops": f["hops"],
            "route": " -> ".join(f["route"]),
            "evidence": [
                f"{e['file']}:{e['line']} {e['excerpt']}" if e else None for e in f["evidence"]
            ],
        }
        for f in found[:3]
    ]
    return {
        "sha": result["sha"],
        "ref": result.get("ref", ""),
        "workflows": result["workflows"],
        "jobs": result["jobs"],
        "uses": uses,
        "routes_from_maintainer": {
            "count": len(found),
            "paths": sum(f["routes"] for f in found),
            "verdicts": sorted({f["verdict"] for f in found}),
            "through_jobs": sorted({f["route"][1] for f in found if len(f["route"]) > 2}),
            "reaches": [f["jewel"] for f in found],
            "examples": examples,
        },
        "checks_on_those_jobs": checks,
        "all_routes": result["summary"]["routes"],
    }


def run(token: str | None) -> dict:
    cases = []
    for case in CASES:
        repo = case["repo"]
        # Pins are judged against the actions' history today, not at the time: leave them out.
        before = summarize(scan_repo(repo, token, case["before"], check_pins=False))
        before["date"] = _commit_date(repo, before["sha"], token)
        cases.append({"repo": repo, "why": case["why"], "before": before})
        refs = sorted({u["uses"] for u in before["uses"]}) or ["not used"]
        print(
            f"{repo:24} {before['sha'][:12]} {before['date'][:10]} "
            f"{', '.join(refs)}: {before['routes_from_maintainer']['count']} routes from the "
            "maintainer"
        )
    return {
        "incident": INCIDENT,
        "foothold": __version__,
        "scanned_on": dt.date.today().isoformat(),
        "foothold_node": FOOTHOLD,
        "cases": cases,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GITHUB_TOKEN is not set; the unauthenticated rate limit is too low", file=sys.stderr)
    try:
        data = run(token)
    except RepoScanError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
