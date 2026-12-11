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


# ---- accepted risk with an expiry date (exceptions: in foothold.yml)

OPENED_BY_PASS_ROLE = ["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"]
# The same change gives Priya two new routes to each of these existing findings.
STRENGTHENED_BY_PASS_ROLE = ["F-1a552d", "F-cd9f86"]


def add_exceptions(root, entries):
    """Append exception entries to root/foothold.yml."""
    path = root / "foothold.yml"
    text = path.read_text()
    if "\nexceptions:" not in text:
        text = text.rstrip("\n") + "\nexceptions:\n"
    for e in entries:
        text += (
            f"  - finding: {e['finding']}\n"
            f"    reason: {e.get('reason', 'Reviewed and accepted for now.')}\n"
            f"    approved_by: {e.get('approved_by', 'security-team')}\n"
            f'    expires: "{e["expires"]}"\n'
        )
    path.write_text(text)


def _pass_role_change(acme, tmp_path, expires, *, on_base=True):
    """A change that opens four paths and adds routes to two more. The exceptions for
    them are on the head side, and on the base side too (approved in an earlier change)
    unless on_base is False."""
    before = tmp_path / "before"
    after = tmp_path / "after"
    shutil.copytree(acme, before)
    shutil.copytree(acme, after)
    authz = before / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    entries = [
        {"finding": f, "expires": expires.get(f, "2099-01-01")}
        for f in OPENED_BY_PASS_ROLE + STRENGTHENED_BY_PASS_ROLE
    ]
    for root in (before, after) if on_base else (after,):
        add_exceptions(root, entries)
    return before, after


def test_active_exception_lets_the_diff_pass_and_is_listed(acme, tmp_path, capsys):
    before, after = _pass_role_change(acme, tmp_path, {})
    assert main(["diff", str(before), str(after), "--markdown", "--fail-on-new"]) == 0
    md = capsys.readouterr().out
    assert "**Accepted risk**" in md
    assert "`F-5b7793` accepted until 2099-01-01 (Reviewed and accepted for now.)" in md


def test_expired_exception_fails_with_its_date(acme, tmp_path, capsys):
    before, after = _pass_role_change(acme, tmp_path, {"F-5b7793": "2020-01-31"})
    assert main(["diff", str(before), str(after), "--markdown", "--fail-on-new"]) == 1
    assert "exception for F-5b7793 expired on 2020-01-31" in capsys.readouterr().out
    # An expired exception fails even when nothing else changed.
    same = tmp_path / "same"
    shutil.copytree(acme, same)
    add_exceptions(same, [{"finding": "F-1a552d", "expires": "2020-01-31"}])
    assert main(["diff", str(same), str(same), "--fail-on-new"]) == 1


def test_new_routes_on_existing_findings_fail_without_an_exception(acme, tmp_path, capsys):
    before, after = tmp_path / "before", tmp_path / "after"
    shutil.copytree(acme, before)
    shutil.copytree(acme, after)
    authz = before / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    for root in (before, after):
        add_exceptions(root, [{"finding": f, "expires": "2099-01-01"} for f in OPENED_BY_PASS_ROLE])
    assert main(["diff", str(before), str(after), "--json", "--fail-on-new"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert sorted(data["regressions"]) == STRENGTHENED_BY_PASS_ROLE


def test_a_change_cannot_accept_the_paths_it_opens(acme, tmp_path, capsys):
    before, after = _pass_role_change(acme, tmp_path, {}, on_base=False)
    assert main(["diff", str(before), str(after), "--markdown", "--fail-on-new"]) == 1
    md = capsys.readouterr().out
    assert "**Accepted risk**" not in md
    assert "F-5b7793: added, until 2099-01-01" in md
    assert "takes effect once it is on the base branch" in md
    # Once the exceptions are on the base side, the same change passes.
    add_exceptions(
        before,
        [
            {"finding": f, "expires": "2099-01-01"}
            for f in OPENED_BY_PASS_ROLE + STRENGTHENED_BY_PASS_ROLE
        ],
    )
    assert main(["diff", str(before), str(after), "--fail-on-new"]) == 0


def test_a_change_cannot_extend_an_exception_for_itself(acme, tmp_path, capsys):
    before, after = _pass_role_change(acme, tmp_path, {"F-5b7793": "2020-01-31"})
    text = (after / "foothold.yml").read_text()
    (after / "foothold.yml").write_text(text.replace('"2020-01-31"', '"2099-12-31"'))
    assert main(["diff", str(before), str(after), "--markdown", "--fail-on-new"]) == 1
    md = capsys.readouterr().out
    assert "exception for F-5b7793 expired on 2020-01-31" in md
    assert "F-5b7793: changed, now until 2099-12-31" in md


def test_exception_for_a_missing_finding_is_listed_as_unused(acme, tmp_path, capsys):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    add_exceptions(root, [{"finding": "F-000000", "expires": "2099-01-01"}])
    assert main(["diff", str(root), str(root), "--markdown", "--fail-on-new"]) == 0
    assert "unused exception for F-000000" in capsys.readouterr().out


def test_route_change_of_an_accepted_path_fails(acme, tmp_path, capsys):
    base = tmp_path / "base"
    head = tmp_path / "head"
    for root in (base, head):
        shutil.copytree(acme, root)
        add_exceptions(root, [{"finding": "F-1a552d", "expires": "2099-01-01"}])
    authz = head / "aws" / "authz.json"
    data = json.loads(authz.read_text())
    priya = next(u for u in data["UserDetailList"] if u["UserName"] == "priya")
    priya["UserPolicyList"][0]["PolicyDocument"]["Statement"][0]["Action"] = ["lambda:GetFunction"]
    authz.write_text(json.dumps(data, indent=2) + "\n")
    assert main(["diff", str(base), str(head), "--markdown", "--fail-on-new"]) == 1
    out = capsys.readouterr().out
    assert "`F-1a552d`: the route changed since the exception was approved" in out


def test_exceptions_are_stored_and_checked(acme, tmp_path):
    from foothold.config import ConfigError, load_config

    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    add_exceptions(
        root,
        [
            {"finding": "F-1a552d", "expires": "2099-01-01"},
            {"finding": "F-000000", "expires": "2020-01-01"},
        ],
    )
    run_scan(root, tmp_path / "s.rl")
    with open_store(tmp_path / "s.rl", readonly=True) as db:
        rows = query(
            db,
            "MATCH (x:Exception) OPTIONAL MATCH (x)-[:ACCEPTS]->(f:Finding) "
            "RETURN x.finding AS id, x.state AS state, f.key AS accepts ORDER BY id",
        )
    got = {r["id"]: (r["state"], r["accepts"]) for r in rows}
    assert got["F-1a552d"] == ("active", "F-1a552d")
    assert got["F-000000"] == ("expired", None)
    bad = tmp_path / "bad"
    shutil.copytree(acme, bad)
    add_exceptions(bad, [{"finding": "F-1a552d", "expires": "next year"}])
    with pytest.raises(ConfigError, match="expires"):
        load_config(bad)


# ---- declarations: crown jewels and identities a change removes

DB_PASSWORD = "arn:aws:secretsmanager:us-east-1:111122223333:secret:prod/db-password"
DB_JEWEL = f"""  - arn: {DB_PASSWORD}
    reason: Production database password
    actions: ["secretsmanager:GetSecretValue"]
"""


def _drop_db_jewel(root):
    path = root / "foothold.yml"
    text = path.read_text()
    assert DB_JEWEL in text
    path.write_text(text.replace(DB_JEWEL, ""))


def test_removing_a_crown_jewel_alone_passes_and_says_why_paths_closed(acme, tmp_path, capsys):
    head = tmp_path / "head"
    shutil.copytree(acme, head)
    _drop_db_jewel(head)
    assert main(["diff", str(acme), str(head), "--markdown", "--fail-on-new"]) == 0
    md = capsys.readouterr().out
    assert "**Closed by a declaration, not by a fix**" in md
    assert f"`F-b45797`: crown jewel {DB_PASSWORD} removed; access may be unchanged" in md
    assert f"crown jewel {DB_PASSWORD} removed" in md.split("**Declarations changed")[1]
    assert "| closed | `F-b45797` |" in md and "closed by a declaration" in md


def test_removing_a_crown_jewel_with_a_configuration_change_fails(acme, tmp_path, capsys):
    head = tmp_path / "head"
    shutil.copytree(acme, head)
    _drop_db_jewel(head)
    authz = head / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    assert main(["diff", str(acme), str(head), "--json", "--fail-on-new"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["declaration_failures"] == [
        f"crown jewel {DB_PASSWORD} removed, in the same change as configuration (aws/authz.json)"
    ]


def test_removing_an_identity_marks_its_paths_closed_by_a_declaration(acme, tmp_path):
    from foothold import declarations

    head = tmp_path / "head"
    shutil.copytree(acme, head)
    path = head / "identities.yml"
    data = path.read_text()
    start = data.index("  - id: dev-sam")
    end = data.index("  - id: build-runner")
    path.write_text(data[:start] + data[end:])
    dec = declarations.compare(acme, head)
    assert dec.identities_removed == ["dev-sam"] and dec.config_changed == []
    base = run_scan(acme, tmp_path / "b.rl").findings
    after = run_scan(head, tmp_path / "h.rl").findings
    d = diff_findings(base, after)
    declarations.judge(d, dec)
    assert set(d.closed_by_declaration) == SAM
    assert d.declaration_failures == []


TEAM_POLICY = """
policies:
  - id: no-preview-admin
    title: The preview role never becomes admin
    severity: high
    cypher: >-
      MATCH (p:Principal {name: 'gha-preview'})-[:CAN_ESCALATE_TO]->(a)
      RETURN p.name AS subject
"""


def _append(root, text):
    path = root / "foothold.yml"
    path.write_text(path.read_text() + text)


def test_marking_an_account_trusted_with_a_configuration_change_fails(acme, tmp_path):
    from foothold import declarations

    head = tmp_path / "head"
    shutil.copytree(acme, head)
    _append(head, '\ntrusted_accounts: ["555566667777"]\n')
    dec = declarations.compare(acme, head)
    assert dec.trusted_added == ["555566667777"]
    assert dec.narrowed() == ["AWS account 555566667777 marked as trusted"]
    d = diff_findings([], [])
    declarations.judge(d, dec)
    assert d.declaration_failures == []  # on its own, a reviewer sees it listed
    assert "AWS account 555566667777 marked as trusted" in d.declarations
    authz = head / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    declarations.judge(d, declarations.compare(acme, head))
    assert d.declaration_failures == [
        "AWS account 555566667777 marked as trusted, in the same change as configuration "
        "(aws/authz.json)"
    ]


def test_a_change_cannot_drop_or_weaken_a_team_policy_with_configuration(acme, tmp_path):
    from foothold import declarations

    base = tmp_path / "base"
    shutil.copytree(acme, base)
    _append(base, TEAM_POLICY)
    added = declarations.compare(acme, base)
    assert added.policies_added == ["no-preview-admin"] and added.narrowed() == []
    weaker = tmp_path / "weaker"
    shutil.copytree(base, weaker)
    path = weaker / "foothold.yml"
    path.write_text(path.read_text().replace("severity: high", "severity: low"))
    assert declarations.compare(base, weaker).narrowed() == ["policy no-preview-admin changed"]
    removed = declarations.compare(base, acme)
    assert removed.narrowed() == ["policy no-preview-admin removed"]
    authz = weaker / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    d = diff_findings([], [])
    declarations.judge(d, declarations.compare(base, weaker))
    assert d.declaration_failures == [
        "policy no-preview-admin changed, in the same change as configuration (aws/authz.json)"
    ]


def _finding(routes: dict[str, str], best: str = "e1 e2"):
    from types import MappingProxyType

    from foothold.paths import Finding, Hop

    a, b, c = ({"key": k, "label": "x", "name": k} for k in ("a", "b", "c"))
    first, second = best.split()
    hops = [Hop(first, "T", a, b, "reachable", []), Hop(second, "T", b, c, "reachable", [])]
    f = Finding("F-test", a, c, "reachable", hops, alternatives=len(routes) - 1)
    f.routes = MappingProxyType(routes)
    return f


def test_an_added_route_on_an_existing_finding_fails_the_check():
    base = _finding({"e1 e2": "reachable", "e3 e4": "reachable"})
    head = _finding({"e1 e2": "reachable", "e3 e4": "reachable", "e5 e6": "reachable"})
    d = diff_findings([base], [head])
    assert [c.id for c in d.regressions] == ["F-test"]
    assert "1 new route(s)" in d.changed[0].reasons and d.failures


def test_a_replaced_route_with_the_same_count_fails_the_check():
    base = _finding({"e1 e2": "reachable", "e3 e4": "reachable"})
    head = _finding({"e1 e2": "reachable", "e5 e6": "reachable"})
    d = diff_findings([base], [head])
    assert [c.id for c in d.regressions] == ["F-test"]
    assert d.changed[0].reasons == ["1 new route(s)"]


def test_a_closed_alternative_route_is_not_a_regression():
    base = _finding({"e1 e2": "reachable", "e3 e4": "reachable"})
    head = _finding({"e1 e2": "reachable"})
    d = diff_findings([base], [head])
    assert d.changed and not d.regressions


def test_a_route_that_gets_stronger_is_a_regression():
    base = _finding({"e1 e2": "reachable", "e3 e4": "unknown"})
    head = _finding({"e1 e2": "reachable", "e3 e4": "reachable"})
    d = diff_findings([base], [head])
    assert [c.id for c in d.regressions] == ["F-test"]


def test_without_route_lists_a_higher_count_still_fails():
    from types import MappingProxyType

    base = _finding({"e1 e2": "reachable", "e3 e4": "reachable"})
    head = _finding({"e1 e2": "reachable", "e3 e4": "reachable", "e5 e6": "reachable"})
    base.routes = head.routes = MappingProxyType({})
    assert [c.id for c in diff_findings([base], [head]).regressions] == ["F-test"]


def test_findings_loaded_from_a_store_get_their_routes(acme, tmp_path):
    from foothold.paths import attach_routes, load_findings

    scanned = run_scan(acme, tmp_path / "a.rl")
    with open_store(tmp_path / "a.rl", readonly=True) as db:
        loaded = load_findings(db)
        attach_routes(db, loaded)
    want = {f.id: dict(f.routes) for f in scanned.findings}
    assert {f.id: dict(f.routes) for f in loaded} == want
    assert all(len(f.routes) == f.alternatives + 1 for f in scanned.findings)
