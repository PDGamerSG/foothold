"""Public workflow census: how often an OIDC-to-AWS job can be started with outside input.

Two steps, so the network part and the analysis stay apart:

    uv run python scripts/census.py fetch --out DIR [--max-repos 500]
    uv run python scripts/census.py count DIR

`fetch` uses GitHub code search (through the `gh` CLI and its login) for workflow files
that use aws-actions/configure-aws-credentials and request `id-token`, keeps public
repositories only, and saves each repository's `.github/workflows/*.yml` under a
numbered folder. It writes no repository names except in DIR/index.json, which stays
local. `count` runs Foothold's GitHub Actions scout alone on each folder, offline, and
prints aggregate counts only.

Limits, stated with the numbers: code search returns at most 1,000 files per query, in
its own relevance order, so this is a convenience sample, not a random one. Only the
workflow files are read: no IAM, no repository settings (deployment environments and
fork approval rules are invisible), so a count is of first hops into a job that holds
an AWS OIDC token, not of complete paths to data.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

QUERY = '"aws-actions/configure-aws-credentials" "id-token" path:.github/workflows'


def _gh(args: list[str]) -> dict | list:
    out = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def fetch(out: Path, max_repos: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    me = _gh(["user"])["login"].lower()
    repos: dict[str, dict] = {}
    for page in range(1, 11):
        try:
            res = _gh(
                [
                    "-X",
                    "GET",
                    "search/code",
                    "-f",
                    f"q={QUERY}",
                    "-f",
                    "per_page=100",
                    "-f",
                    f"page={page}",
                ]
            )
        except subprocess.CalledProcessError as exc:
            print(f"search page {page} failed: {exc.stderr.strip()[:120]}", file=sys.stderr)
            break
        for item in res.get("items", []):
            repo = item["repository"]
            if repo.get("private") or repo["owner"]["login"].lower() == me:
                continue
            repos.setdefault(repo["full_name"], repo)
        print(f"search page {page}: {len(repos)} public repositories so far", file=sys.stderr)
        if len(res.get("items", [])) < 100 or len(repos) >= max_repos:
            break
        time.sleep(7)  # code search allows 10 requests a minute
    index_file = out / "index.json"
    index = json.loads(index_file.read_text()) if index_file.exists() else {}
    done = set(index.values())
    for n, name in enumerate(sorted(repos)[:max_repos]):
        folder = out / f"r{n:04d}"
        if name in done or (folder / "repo.json").exists():
            continue  # fetched by an earlier run
        wf = folder / ".github" / "workflows"
        try:
            listing = _gh([f"repos/{name}/contents/.github/workflows"])
            files = [
                f
                for f in listing
                if isinstance(f, dict) and f.get("name", "").endswith((".yml", ".yaml"))
            ]
            if not files:
                continue
            wf.mkdir(parents=True, exist_ok=True)
            for f in files:
                url = f.get("download_url")
                if not url or not url.startswith("https://raw.githubusercontent.com/"):
                    continue
                with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 (fixed host)
                    (wf / f["name"]).write_bytes(resp.read(2_000_000))
        except (subprocess.CalledProcessError, OSError) as exc:
            print(f"skipped repository {n}: {type(exc).__name__}", file=sys.stderr)
            continue
        default = repos[name].get("default_branch") or "main"
        (folder / "repo.json").write_text(json.dumps({"default_branch": default}))
        index[folder.name] = name
        index_file.write_text(json.dumps(index, indent=2))
        if n % 50 == 0:
            print(f"fetched {n + 1} repositories", file=sys.stderr)
    (out / "index.json").write_text(json.dumps(index, indent=2))
    print(f"fetched {len(index)} repositories into {out}", file=sys.stderr)


def count(root: Path) -> dict:
    from foothold.config import Config, RepoConfig
    from foothold.scouts import github

    totals = {
        "repositories": 0,
        "workflow_files": 0,
        "unreadable_repositories": 0,
        "with_aws_oidc_job": 0,
        "oidc_job_started_by_outsiders": 0,
        "oidc_job_maybe_started_by_outsiders": 0,
        "oidc_job_with_unpinned_third_party_action": 0,
        "oidc_job_with_unpinned_action_not_from_aws": 0,
        "oidc_job_with_ci_agent_outsiders_can_start": 0,
    }
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        wf_dir = folder / ".github" / "workflows"
        if not wf_dir.is_dir():
            continue
        meta_file = folder / "repo.json"
        meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
        repo = RepoConfig(
            f"census/{folder.name}", ".", "public", meta.get("default_branch", "main")
        )
        cfg = Config(root=folder, doc=None, org="census", aws_account="000000000000", repos=[repo])
        totals["repositories"] += 1
        totals["workflow_files"] += len(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")))
        try:
            jobs = github.load_jobs(cfg).jobs
        except Exception:
            totals["unreadable_repositories"] += 1
            continue
        aws = [j for j in jobs if j.id_token and j.roles]
        if not aws:
            continue
        totals["with_aws_oidc_job"] += 1
        if any(j.untrusted_reasons for j in aws):
            totals["oidc_job_started_by_outsiders"] += 1
        elif any(j.maybe_untrusted for j in aws):
            totals["oidc_job_maybe_started_by_outsiders"] += 1
        if any(j.unpinned for j in aws):
            totals["oidc_job_with_unpinned_third_party_action"] += 1
        if any(not uses.startswith("aws-actions/") for j in aws for uses, _ in j.unpinned):
            totals["oidc_job_with_unpinned_action_not_from_aws"] += 1
        if any(j.agents for j in aws):
            totals["oidc_job_with_ci_agent_outsiders_can_start"] += 1
    return totals


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    f.add_argument("--max-repos", type=int, default=500)
    c = sub.add_parser("count")
    c.add_argument("dir")
    args = ap.parse_args()
    if args.cmd == "fetch":
        fetch(Path(args.out), args.max_repos)
    else:
        print(json.dumps(count(Path(args.dir)), indent=2))


if __name__ == "__main__":
    main()
