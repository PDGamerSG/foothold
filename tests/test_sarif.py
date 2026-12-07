from conftest import ROOT

from foothold.paths import evidence_for, load_findings
from foothold.sarif import to_sarif
from foothold.store import open_store, query

STORE = ROOT / "stores" / "acme.rl"


def _inputs():
    with open_store(STORE, readonly=True) as db:
        findings = load_findings(db)
        keys = sorted({k for f in findings for h in f.hops for k in h.evidence})
        evidence = evidence_for(db, keys)
        fixes = {
            r["x"]["finding"]: r["x"]
            for r in query(db, "MATCH (x:Fix {best: true}) RETURN x {.*} AS x")
        }
    return findings, evidence, fixes


def test_one_result_per_finding_with_rule_and_location():
    findings, evidence, fixes = _inputs()
    log = to_sarif(findings, evidence, fixes)
    assert log["version"] == "2.1.0"
    run = log["runs"][0]
    assert [r["id"] for r in run["tool"]["driver"]["rules"]] == ["FH001", "FH003"]
    results = run["results"]
    assert len(results) == len(findings) == 13
    model = {f.id for f in findings if f.model_dependent}
    for r, f in zip(results, findings, strict=True):
        if f.id in model:
            assert r["ruleId"] == "FH003" and r["level"] == "warning"
        else:
            assert r["ruleId"] == "FH001" and r["level"] == "error"
        loc = r["locations"][0]["physicalLocation"]
        assert loc["region"]["startLine"] >= 1
        assert not loc["artifactLocation"]["uri"].startswith("/")
    fps = {r["partialFingerprints"]["footholdRoute/v1"] for r in results}
    assert len(fps) == 13


def test_primary_location_is_the_line_the_fix_changes():
    findings, evidence, fixes = _inputs()
    log = to_sarif(findings, evidence, fixes)
    by_id = {r["properties"]["finding"]: r for r in log["runs"][0]["results"]}
    # The best fix for F-5d572c pins the third-party action in the deploy workflow.
    loc = by_id["F-5d572c"]["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "repos/acme-api/.github/workflows/deploy.yml"
    assert by_id["F-5d572c"]["properties"]["bestFix"]["status"] == "accepted"


def test_code_flow_has_one_step_per_hop_and_uri_base():
    findings, evidence, fixes = _inputs()
    log = to_sarif(findings, evidence, fixes, uri_base="fixtures/acme")
    r = next(x for x in log["runs"][0]["results"] if x["properties"]["finding"] == "F-5b7793")
    steps = r["codeFlows"][0]["threadFlows"][0]["locations"]
    f = next(x for x in findings if x.id == "F-5b7793")
    assert len(steps) == len(f.hops)
    uris = {s["location"]["physicalLocation"]["artifactLocation"]["uri"] for s in steps}
    assert all(u.startswith("fixtures/acme/") for u in uris)
    assert "Any GitHub user runs code in" in steps[0]["location"]["message"]["text"]


def test_unknown_findings_use_the_warning_rule():
    findings, evidence, _ = _inputs()
    findings[0].verdict = "unknown"
    log = to_sarif(findings[:1], evidence)
    run = log["runs"][0]
    assert [r["id"] for r in run["tool"]["driver"]["rules"]] == ["FH002"]
    assert run["results"][0]["level"] == "warning"
    assert run["results"][0]["ruleIndex"] == 0


def test_paths_command_writes_sarif(tmp_path):
    import json

    from foothold.cli import main

    out = tmp_path / "foothold.sarif"
    assert main(["paths", str(STORE), "--sarif", str(out), "--uri-base", "fixtures/acme/"]) == 0
    log = json.loads(out.read_text())
    uri = log["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]
    assert uri["uri"].startswith("fixtures/acme/") and "//" not in uri["uri"]


def test_accepted_risk_is_a_suppressed_result():
    findings, evidence, fixes = _inputs()
    with open_store(STORE, readonly=True) as db:
        rows = query(db, "MATCH (x:Exception) RETURN x {.*} AS x")
    exceptions = {r["x"]["finding"]: r["x"] for r in rows}
    log = to_sarif(findings, evidence, fixes, "", exceptions)
    by_id = {r["properties"]["finding"]: r for r in log["runs"][0]["results"]}
    [s] = by_id["F-1df10a"]["suppressions"]
    assert s["kind"] == "external" and s["status"] == "accepted"
    assert "data-platform-leads" in s["justification"] and "2027-06-30" in s["justification"]
    assert all("suppressions" not in r for fid, r in by_id.items() if fid != "F-1df10a")
