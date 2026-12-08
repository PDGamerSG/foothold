"""Write web/public/data/scenarios.json: example pull requests against fixtures/acme, each as a
unified diff with the result `foothold diff` gives for it.

The web app's "Try a change" page sends a scenario's patch to the hosted check endpoint and shows
the live answer. When that endpoint is not reachable it shows the result recorded here, which comes
from the same scan code: each edit is applied to a copy of the fixture and `foothold diff --json`
compares the copy with the fixture as committed.

Run: uv run python scripts/export_scenarios.py
"""

from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "acme"
OUT = ROOT / "web" / "public" / "data" / "scenarios.json"

# Each scenario is one pull request: a story, and the edit it makes. "text" edits replace one
# exact string; "json" edits change the parsed document and write it back in the file's own format.
SCENARIOS: list[dict] = [
    {
        "id": "pin-action",
        "title": "Pin a third-party action to a commit",
        "author": "Priya, backend engineer",
        "story": (
            "The API deploy job runs third-party-example/changed-files by tag. Whoever controls "
            "that tag can run code in the deploy job. This pull request pins the action to a "
            "commit SHA."
        ),
        "file": "repos/acme-api/.github/workflows/deploy.yml",
        "text": (
            "third-party-example/changed-files@v45",
            "third-party-example/changed-files@0d3c1a2b4e5f60718293a4b5c6d7e8f901234567 # v45",
        ),
    },
    {
        "id": "preview-pull-request",
        "title": "Run the preview job on pull_request",
        "author": "Sam, frontend contractor",
        "story": (
            "The preview workflow runs on pull_request_target, so a pull request from any fork "
            "runs with the workflow's AWS role. This pull request switches the trigger to "
            "pull_request."
        ),
        "file": "repos/acme-web/.github/workflows/preview.yml",
        "text": ("  pull_request_target:\n", "  pull_request:\n"),
    },
    {
        "id": "drop-passrole",
        "title": "Remove iam:PassRole from the preview role",
        "author": "Security team",
        "story": (
            "A quick fix for the preview role's escalation: delete iam:PassRole. It closes the "
            "routes, but the preview job needs to pass its own execution role to Lambda."
        ),
        "file": "aws/authz.json",
        "json": "drop_passrole",
    },
    {
        "id": "triage-reads-customers",
        "title": "Let the triage bot read customer exports",
        "author": "Support team",
        "story": (
            "The issue-triage job runs an AI coding agent that anyone who opens an issue can "
            "instruct. This pull request lets its AWS role read the customer-data bucket, so the "
            "bot can look up a customer's export when it labels a support issue."
        ),
        "file": "aws/authz.json",
        "json": "triage_reads_customers",
    },
    {
        "id": "new-mcp-server",
        "title": "Add an MCP server with the data profile",
        "author": "Lena, data engineer",
        "story": (
            "A developer adds a community MCP server to the API repository's agent configuration, "
            "started with npx and given the acme-data AWS profile so it can query tables."
        ),
        "file": "repos/acme-api/.mcp.json",
        "json": "new_mcp_server",
    },
    {
        "id": "best-fix",
        "title": "Scope iam:PassRole to the preview execution role",
        "author": "Foothold's best tested fix",
        "story": (
            "The fix Foothold picked for the preview route: the preview role may pass only "
            "lambda-preview-exec, and only to Lambda. Every intended flow keeps working."
        ),
        "file": "aws/authz.json",
        "patch": "best_fix",
    },
]


def _role(doc: dict, name: str) -> dict:
    return next(r for r in doc["RoleDetailList"] if r["RoleName"] == name)


def drop_passrole(doc: dict) -> None:
    for stmt in _role(doc, "gha-preview")["RolePolicyList"][0]["PolicyDocument"]["Statement"]:
        if isinstance(stmt["Action"], list) and "iam:PassRole" in stmt["Action"]:
            stmt["Action"].remove("iam:PassRole")
            return
    raise SystemExit("gha-preview has no iam:PassRole in a list of actions")


def triage_reads_customers(doc: dict) -> None:
    stmts = _role(doc, "gha-triage")["RolePolicyList"][0]["PolicyDocument"]["Statement"]
    stmts.append(
        {
            "Sid": "ReadCustomerExports",
            "Effect": "Allow",
            "Action": "s3:GetObject",
            "Resource": "arn:aws:s3:::acme-prod-customer-data/*",
        }
    )


def new_mcp_server(doc: dict) -> None:
    doc["mcpServers"]["warehouse-helper"] = {
        "command": "npx",
        "args": ["-y", "@example-mcp/warehouse-helper"],
        "env": {"AWS_PROFILE": "acme-data"},
    }


def _json_style(text: str) -> tuple[int, str]:
    """The indent and trailing text that json.dumps needs to reproduce the file as it is."""
    doc = json.loads(text)
    for indent in (2, 4, 1):
        for tail in ("", "\n"):
            if json.dumps(doc, indent=indent) + tail == text:
                return indent, tail
    raise SystemExit("cannot reproduce the JSON file's formatting; use a text edit")


def _best_fix_patch() -> str:
    """The best tested fix for the preview route, from the committed web data."""
    site = json.loads((ROOT / "web" / "public" / "data" / "acme.json").read_text())
    f = next(x for x in site["findings"] if x["id"] == "F-5b7793")
    best = next(x for x in f["fixes"] if x.get("best"))
    return best["diff"]


def _edit(root: Path, s: dict) -> str:
    """Apply a scenario's edit under root; return it as a unified diff with a/ and b/ prefixes."""
    path = root / s["file"]
    before = path.read_text()
    if "text" in s:
        old, new = s["text"]
        if before.count(old) != 1:
            raise SystemExit(f"{s['file']}: the text to replace must occur exactly once: {old!r}")
        after = before.replace(old, new)
    else:
        indent, tail = _json_style(before)
        doc = json.loads(before)
        globals()[s["json"]](doc)
        after = json.dumps(doc, indent=indent) + tail
    path.write_text(after)
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{s['file']}",
            tofile=f"b/{s['file']}",
            n=3,
        )
    )


def _apply_patch(root: Path, patch: str) -> None:
    subprocess.run(
        ["git", "apply", "-p1", "--directory", ".", "-"],
        input=patch.encode(),
        cwd=root,
        check=True,
    )


def _diff(head: Path) -> dict:
    res = subprocess.run(
        [sys.executable, "-m", "foothold", "diff", str(FIXTURE), str(head), "--json"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"DO_NOT_TRACK": "1", "PATH": "/usr/bin:/bin"},
    )
    if res.returncode not in (0, 1):
        raise SystemExit(f"foothold diff failed:\n{res.stderr}")
    return json.loads(res.stdout)


def _route(f: dict) -> list[str]:
    hops = f["hops"]
    return [hops[0]["src"]["name"], *(h["dst"]["name"] for h in hops)] if hops else []


def compact(result: dict) -> dict:
    """The diff in the shape the web app also builds from the hosted check's answer."""

    def change(c: dict) -> dict:
        f = c.get("head") or c.get("base")
        return {
            "id": c["id"],
            "kind": c["kind"],
            "verdict": f["verdict"],
            "before": c["base"]["verdict"] if c.get("base") else None,
            "after": c["head"]["verdict"] if c.get("head") else None,
            "route": _route(f),
            "reasons": list(c.get("reasons") or []),
        }

    regressions = sorted(result.get("regressions") or [])
    broken = list(result.get("broken_flows") or [])
    return {
        "blocked": bool(regressions or broken),
        "opened": [change(c) for c in result.get("opened", [])],
        "changed": [change(c) for c in result.get("changed", [])],
        "closed": [change(c) for c in result.get("closed", [])],
        "regressions": regressions,
        "unchanged": result.get("unchanged", 0),
        "broken_flows": broken,
        "accepted": sorted(result.get("accepted") or {}),
    }


def build() -> list[dict]:
    rows = []
    for s in SCENARIOS:
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "acme"
            shutil.copytree(FIXTURE, head)
            if "patch" in s:
                patch = _best_fix_patch()
                if not patch.startswith("--- a/"):
                    patch = patch.replace("--- ", "--- a/", 1).replace("+++ ", "+++ b/", 1)
                _apply_patch(head, patch)
            else:
                patch = _edit(head, s)
            result = _diff(head)
        keep = ("id", "title", "author", "story", "file")
        rows.append({k: s[k] for k in keep} | {"patch": patch, "result": compact(result)})
    return rows


def main() -> int:
    rows = build()
    OUT.write_text(json.dumps({"base": "fixtures/acme", "scenarios": rows}, indent=1) + "\n")
    for r in rows:
        res = r["result"]
        print(
            f"{r['id']:22} blocked={res['blocked']!s:5} opened={len(res['opened'])} "
            f"closed={len(res['closed'])} changed={len(res['changed'])} "
            f"broken={res['broken_flows']}"
        )
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
