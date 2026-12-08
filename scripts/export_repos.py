"""Scan an account's public repositories with `foothold repo` and write the results for the web app.

    GITHUB_TOKEN=... uv run python scripts/export_repos.py [--owner PDGamerSG]

Writes web/public/data/repos/index.json (one summary per repository that has workflows) and
web/public/data/repos/<name>.json (the full result). Only public repositories are listed and
scanned; forks are kept and marked, since a fork runs its own copy of the upstream workflows.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

from foothold.repo_scan import RepoScanError, build_org_store, fetch_workflows, scan_workflows

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "data" / "repos"
STORE = ROOT / "stores" / "repos.rl"
KEEP_ROWS = 15


def _repos(owner: str, token: str | None) -> list[dict]:
    out, page = [], 1
    while True:
        url = f"https://api.github.com/users/{owner}/repos?per_page=100&type=owner&page={page}"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "foothold-export"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
            batch = json.load(r)
        out += [x for x in batch if not x.get("private") and not x.get("archived")]
        if len(batch) < 100:
            return out
        page += 1


def _trim(result: dict) -> dict:
    for q in result["queries"].values():
        q["rows"] = q["rows"][:KEEP_ROWS]
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--owner", default="PDGamerSG")
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    index = []
    all_files: dict[str, dict[str, str]] = {}
    for meta in sorted(_repos(args.owner, token), key=lambda x: x["name"].lower()):
        full = meta["full_name"]
        try:
            got = fetch_workflows(full, token)
            result = scan_workflows(full, got["files"], got["sha"])
            result.update(default_branch=got["default_branch"], fork=got["fork"])
        except RepoScanError as exc:
            print(f"skip {full}: {exc.code}", file=sys.stderr)
            continue
        if not result["workflows"]:
            continue
        all_files[full] = got["files"]
        result.update(
            description=meta.get("description") or "",
            stars=meta.get("stargazers_count", 0),
            upstream=None,
        )
        (OUT / f"{meta['name']}.json").write_text(json.dumps(_trim(result), indent=1) + "\n")
        index.append(
            {
                "repo": full,
                "name": meta["name"],
                "fork": result["fork"],
                "sha": result["sha"],
                "description": result["description"],
                "workflows": result["workflows"],
                "jobs": result["jobs"],
                "graph": result["graph"],
                "summary": result["summary"],
            }
        )
        s = result["summary"]
        print(f"{full:55} routes={s['routes']:3} anyone={s['from_anyone']:3} high={s['high']}")
    index.sort(key=lambda r: (-r["summary"]["high"], -r["summary"]["from_anyone"], r["name"]))
    # Every repository in one Relate store, so shared footholds join up across repositories.
    org = build_org_store(args.owner, all_files, STORE)
    for q in org["queries"].values():
        q["rows"] = q["rows"][:KEEP_ROWS]
    (OUT / "index.json").write_text(
        json.dumps({"owner": args.owner, "repos": index, "org": org}, indent=1) + "\n"
    )
    print(f"org store {STORE.relative_to(ROOT)}: {org['graph']}, {org['routes']} routes")
    print(f"wrote {len(index)} repositories to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
