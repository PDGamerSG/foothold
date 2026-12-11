"""foothold check: guardrail policies as read-only Cypher queries over a scan store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from foothold import policies
from foothold.cli import main
from foothold.store import open_store

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "stores" / "acme.rl"
EXAMPLES = ROOT / "examples" / "policies.yml"


@pytest.fixture(scope="module")
def results() -> dict[str, policies.Result]:
    with open_store(STORE, readonly=True) as db:
        return {r.policy.id: r for r in policies.run(db, policies.select([]))}


def test_built_in_policies_on_acme(results) -> None:
    status = {k: r.status for k, r in results.items()}
    assert status["outsider-reaches-data"] == "fail"
    assert status["agent-on-route"] == "fail"
    assert status["agent-lethal-trifecta"] == "pass"  # no Acme agent both reads and sends
    assert status["intended-flow-broken"] == "pass"
    assert status["accepted-risk-lapsed"] == "pass"
    # Lena's route has no fix, but an active accepted risk covers it.
    assert status["route-without-tested-fix"] == "pass"
    outsiders = {(v["subject"], v["target"]) for v in results["outsider-reaches-data"].violations}
    assert ("Any GitHub user", "acme-prod-customer-data") in outsiders
    assert all(v["finding"].startswith("F-") for v in results["outsider-reaches-data"].violations)


def test_violations_carry_file_and_line(results) -> None:
    rows = results["outsider-code-in-cloud-job"].violations
    by_subject = {r["subject"]: r for r in rows}
    ev = by_subject["Any GitHub user"]["evidence"]
    assert ev["file"] == "repos/acme-web/.github/workflows/preview.yml" and ev["line"] > 0
    assert by_subject["Any GitHub user"]["detail"] == "gha-preview"


def test_a_path_policy_finds_laptops_that_become_admin(results) -> None:
    rows = results["laptop-becomes-admin"].violations
    assert {r["subject"] for r in rows} >= {"Priya (backend engineer laptop)"}
    assert all(r["target"] == "Account administrator" for r in rows)


def test_team_policies_from_a_file() -> None:
    extra = policies.load_file(EXAMPLES)
    assert [p.id for p in extra] == [
        "no-pr-target-job-to-data",
        "contractor-no-prod-data",
        "few-footholds-per-jewel",
    ]
    with open_store(STORE, readonly=True) as db:
        got = {r.policy.id: r for r in policies.run(db, extra)}
    assert {v["target"] for v in got["no-pr-target-job-to-data"].violations} == {
        "acme-prod-customer-data",
        "db-password",
    }
    assert got["contractor-no-prod-data"].status == "fail"
    assert got["few-footholds-per-jewel"].status == "fail"


def test_writes_and_call_are_refused(tmp_path) -> None:
    for cypher in (
        "MATCH (n) DETACH DELETE n",
        "MATCH (n) SET n.x = 1 RETURN n.key AS subject",
        "CALL db.labels() YIELD label RETURN label AS subject",
    ):
        f = tmp_path / "p.yml"
        f.write_text(json.dumps({"policies": [{"id": "bad-one", "cypher": cypher}]}))
        with pytest.raises(policies.PolicyError):
            policies.load_file(f)
    # A keyword inside a string literal is data, not a write.
    f.write_text(
        json.dumps(
            {
                "policies": [
                    {"id": "ok-one", "cypher": "MATCH (n {name: 'SET'}) RETURN n.key AS subject"}
                ]
            }
        )
    )
    assert policies.load_file(f)[0].id == "ok-one"


def test_a_broken_user_policy_does_not_stop_the_others(tmp_path) -> None:
    bad = policies.Policy("broken", "Broken", "low", "", "MATCH (n RETURN n")
    nosubject = policies.Policy(
        "no-subject", "No subject", "low", "", "MATCH (n:Scan) RETURN n.key AS k"
    )
    with open_store(STORE, readonly=True) as db:
        got = {r.policy.id: r for r in policies.run(db, [bad, nosubject, policies.BUILT_IN[0]])}
    assert got["broken"].status == "error" and got["broken"].error
    assert got["no-subject"].status == "error"
    assert got["outsider-reaches-data"].status == "fail"


def test_finding_policies_do_not_apply_to_a_repository_store(tmp_path) -> None:
    from foothold.repo_scan import _graph
    from foothold.store import write_graph

    wf = (ROOT / "tests" / "data" / "repo_scan" / "preview.yml").read_text()
    g, _, _ = _graph("example-org/app", {".github/workflows/preview.yml": wf}, tmp_path)
    store = tmp_path / "repo.rl"
    write_graph(g, store, {"input": "example-org/app", "mode": "repo"})
    with open_store(store, readonly=True) as db:
        got = {r.policy.id: r.status for r in policies.run(db, policies.select([]))}
    assert got["outsider-reaches-data"] == "not-applicable"
    # Edge-level policies still answer on a repository's graph.
    assert got["outsider-code-in-cloud-job"] == "fail"


def test_cli_exit_codes_sarif_and_markdown(tmp_path, capsys) -> None:
    sarif = tmp_path / "policies.sarif"
    md = tmp_path / "policies.md"
    code = main(["check", str(STORE), "--sarif", str(sarif), "--markdown-out", str(md)])
    assert code == 1  # a high-severity policy fails
    out = capsys.readouterr().out
    assert "FAIL" in out and "outsider-reaches-data" in out
    doc = json.loads(sarif.read_text())
    results = doc["runs"][0]["results"]
    assert any(r["ruleId"] == "policy/outsider-code-in-cloud-job" for r in results)
    assert any("locations" in r for r in results)
    assert "### Foothold policies" in md.read_text()
    assert main(["check", str(STORE), "--only", "intended-flow-broken"]) == 0
    assert main(["check", str(STORE), "--fail-on", "never"]) == 0
    assert main(["check", str(STORE), "--only", "no-such-policy"]) == 2


def test_cli_scans_an_input_folder_and_reads_its_policies(tmp_path, capsys) -> None:
    import shutil

    acme = tmp_path / "acme"
    shutil.copytree(ROOT / "fixtures" / "acme", acme)
    with (acme / "foothold.yml").open("a") as f:
        f.write(
            "\npolicies:\n"
            "  - id: flows-declared\n"
            "    title: At least one intended flow is declared\n"
            "    severity: low\n"
            "    cypher: |\n"
            "      MATCH (s:Scan) WHERE NOT EXISTS { MATCH (:IntendedFlow) }\n"
            "      RETURN s.key AS subject\n"
        )
    code = main(["check", str(acme), "--only", "flows-declared", "--json"])
    body = json.loads(capsys.readouterr().out)
    assert code == 0
    assert body[0]["id"] == "flows-declared" and body[0]["status"] == "pass"
    assert body[0]["source"].startswith("foothold.yml")


def test_the_web_app_s_policies_match_the_scan() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "export_policies", ROOT / "scripts" / "export_policies.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    committed = json.loads((ROOT / "web" / "public" / "data" / "policies.json").read_text())
    assert committed == json.loads(json.dumps(mod.build())), (
        "web/public/data/policies.json is stale: run uv run python scripts/export_policies.py"
    )
