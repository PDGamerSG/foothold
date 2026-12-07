import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from foothold.cli import main
from foothold.diff import diff_findings, to_markdown
from foothold.scan import run_scan
from foothold.store import open_store, query

OUTSIDER = {"F-5b7793", "F-b45797"}
SAM = {"F-04cdb9", "F-f92f3c"}


PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'


def _scoped_passrole(root):
    authz = root / "aws" / "authz.json"
    data = json.loads(authz.read_text())
    role = next(r for r in data["RoleDetailList"] if r["RoleName"] == "gha-preview")
    stmts = role["RolePolicyList"][0]["PolicyDocument"]["Statement"]
    stmts[1]["Action"] = ["lambda:CreateFunction", "lambda:InvokeFunction"]
    stmts.append(
        {
            "Effect": "Allow",
            "Action": "iam:PassRole",
            "Resource": "arn:aws:iam::111122223333:role/lambda-preview-exec",
        }
    )
    authz.write_text(json.dumps(data, indent=2) + "\n")


def test_same_inputs_have_no_diff(acme, tmp_path):
    a = run_scan(acme, tmp_path / "a.rl")
    b = run_scan(acme, tmp_path / "b.rl")
    d = diff_findings(a.findings, b.findings)
    assert d.empty and d.unchanged == len(a.findings)
    assert "No attack path" in to_markdown(d)


def test_scoping_passrole_closes_ci_paths(acme, tmp_path):
    head = tmp_path / "head"
    shutil.copytree(acme, head)
    _scoped_passrole(head)
    base = run_scan(acme, tmp_path / "a.rl")
    after = run_scan(head, tmp_path / "b.rl")
    d = diff_findings(
        base.findings,
        after.findings,
        {f.id: f.verdict for f in base.flows},
        {f.id: f.verdict for f in after.flows},
    )
    assert {c.id for c in d.closed} == OUTSIDER | SAM
    assert not d.opened and not d.regressions and not d.broken_flows
    priya = {c.id: c for c in d.changed}
    assert priya["F-1a552d"].reasons == ["routes 3 -> 1"]
    assert "| closed | `F-5b7793` |" in to_markdown(d)


def test_cli_diff_fails_on_broken_flow(acme, tmp_path, capsys):
    head = tmp_path / "head"
    shutil.copytree(acme, head)
    deploy = head / "repos/acme-api/.github/workflows/deploy.yml"
    deploy.write_text(deploy.read_text().replace("  id-token: write\n", ""))
    assert main(["diff", str(acme), str(head), "--fail-on-new"]) == 1
    out = capsys.readouterr().out
    assert "deploy-api" in out and "broken" in out
    # Stores work too, and the JSON form lists the closed paths.
    run_scan(acme, tmp_path / "a.rl")
    run_scan(head, tmp_path / "b.rl")
    report = tmp_path / "review.md"
    args = ["diff", str(tmp_path / "a.rl"), str(tmp_path / "b.rl")]
    assert main([*args, "--json", "--markdown-out", str(report), "--fail-on-new"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert {c["id"] for c in data["closed"]} == {"F-5d572c", "F-66d765"}
    assert [f["id"] for f in data["flows"]] == ["deploy-api"]
    assert data["broken_flows"] == ["deploy-api"]
    assert data["regressions"] == []
    assert "`deploy-api`: reachable → unreachable (**broken**)" in report.read_text()

    assert main([*args, "--json", "--markdown-out", str(tmp_path)]) == 2
    failed = capsys.readouterr()
    assert not failed.out
    assert "Could not write Markdown report" in failed.err


def test_missing_identities_are_reported_and_can_block_merge(acme, tmp_path, capsys):
    head = tmp_path / "head"
    shutil.copytree(acme, head)
    (head / "identities.yml").unlink()
    base_store, head_store = tmp_path / "base.rl", tmp_path / "head.rl"
    run_scan(acme, base_store)
    run_scan(head, head_store)

    args = ["diff", str(base_store), str(head_store)]
    assert main([*args, "--fail-on-new", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["scope_comparable"] is True
    assert data["scope_lost"] == ["Declared identities (identities.yml)"]
    assert data["closed"] and not data["regressions"] and not data["broken_flows"]

    assert main([*args, "--fail-on-scope-loss", "--markdown"]) == 1
    report = capsys.readouterr().out
    assert "Scan scope lost" in report and "Declared identities (identities.yml)" in report


def test_legacy_store_cannot_pass_required_scope_check(acme, tmp_path, capsys):
    # A store written before scans recorded their scope has no Scan.scope.
    legacy = tmp_path / "legacy.rl"
    run_scan(acme, legacy)
    with open_store(legacy) as db:
        query(db, "MATCH (s:Scan {key: 'scan'}) REMOVE s.scope")
    args = ["diff", str(legacy), str(acme), "--markdown"]
    assert main(args) == 0
    assert "Scan scope cannot be compared" in capsys.readouterr().out
    assert main([*args, "--fail-on-scope-loss"]) == 1


@pytest.fixture(scope="module")
def readme_example():
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        ["bash", "scripts/demo_diff.sh"],
        cwd=root,
        env={**os.environ, "PYTHON": sys.executable},
        capture_output=True,
        text=True,
        timeout=300,
    )
    return SimpleNamespace(run=run, markdown=run.stdout, root=root)


def test_readme_pull_request_example_reproduces(readme_example):
    run, root = readme_example.run, readme_example.root
    assert run.returncode == 1, run.stderr
    assert "**4 opened**, **0 closed**, 2 changed, 7 unchanged." in run.stdout
    readme = (root / "README.md").read_text()
    assert "**4 opened**, **0 closed**, 2 changed, 7 unchanged." in readme


def test_markdown_report_draws_each_opened_path(readme_example):
    md = readme_example.markdown
    assert md.count("```mermaid") == 4
    assert "flowchart LR" in md
    assert '"Any GitHub user"' in md


def test_mermaid_labels_cannot_break_out_of_their_quotes():
    from foothold.diff import _mermaid_label

    assert _mermaid_label('a"b]c') == "a'b)c"
    assert _mermaid_label("x[`y`]\nz|w") == "x(y) z/w"


def test_suggested_fixes_show_the_tested_patch_once(acme, tmp_path):
    before = tmp_path / "before"
    shutil.copytree(acme, before)
    authz = before / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    out = tmp_path / "report.md"
    args = ["diff", str(before), str(acme), "--markdown-out", str(out), "--suggest-fixes"]
    assert main(args) == 0
    md = out.read_text()
    assert md.count("```diff") == 1
    assert "Tested fix: Let gha-preview pass only lambda-preview-exec" in md
    assert md.count("the same patch as for") == 3
