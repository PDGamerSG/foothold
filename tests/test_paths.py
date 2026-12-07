from foothold.cli import main
from foothold.paths import load_findings
from foothold.scan import run_scan
from foothold.store import open_store

ACCT = "111122223333"
CUSTOMER_DATA = "arn:aws:s3:::acme-prod-customer-data"


def scan(acme, tmp_path):
    out = tmp_path / "acme.rl"
    return out, run_scan(acme, out)


def test_expected_footholds_reach_customer_data(acme, tmp_path):
    _, result = scan(acme, tmp_path)
    reach = {f.foothold["key"] for f in result.findings if f.jewel["key"] == CUSTOMER_DATA}
    assert reach == {
        "github:anyone",
        "maintainer:third-party-example/changed-files",
        "dev-priya",
        "dev-sam",
        "build-runner",
        "dev-lena",
        "maintainer:mcp:@example-mcp/aws-helper",
    }
    exact = [f for f in result.findings if not f.model_dependent]
    assert all(f.verdict == "reachable" for f in exact)


def test_outsider_path_crosses_every_layer(acme, tmp_path):
    _, result = scan(acme, tmp_path)
    f = next(
        f
        for f in result.findings
        if f.foothold["key"] == "github:anyone" and f.jewel["key"] == CUSTOMER_DATA
    )
    assert f.layers == ["identity", "ci", "cloud", "data"]
    assert [h.type for h in f.hops] == [
        "CAN_RUN_CODE_IN",
        "ASSUMES_VIA_OIDC",
        "CAN_ESCALATE_TO",
        "ALLOWED",
    ]
    assert all(h.evidence for h in f.hops)


def test_findings_round_trip_through_store(acme, tmp_path):
    out, result = scan(acme, tmp_path)
    with open_store(out) as db:
        loaded = load_findings(db)
    assert {f.id for f in loaded} == {f.id for f in result.findings}
    assert {f.signature for f in loaded} == {f.signature for f in result.findings}


def test_cli_paths_and_why(acme, tmp_path, capsys):
    out, result = scan(acme, tmp_path)
    assert main(["paths", str(out), "--json"]) == 0
    assert result.findings[0].id in capsys.readouterr().out
    assert main(["why", str(out), result.findings[0].id]) == 0
    assert "evidence" in capsys.readouterr().out
    assert main(["why", str(out), "F-nope"]) == 2
