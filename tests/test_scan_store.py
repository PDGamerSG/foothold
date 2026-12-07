import hashlib

from foothold.scan import run_scan
from foothold.store import open_store, query


def test_scan_writes_identities_and_intent(acme, tmp_path):
    out = tmp_path / "acme.rl"
    result = run_scan(acme, out)
    assert out.exists()
    assert result.counts["nodes"] > 0

    with open_store(out) as db:
        jewels = query(db, "MATCH (r:Resource {crown_jewel: true}) RETURN r.key AS k ORDER BY k")
        assert [j["k"] for j in jewels] == [
            "arn:aws:s3:::acme-prod-customer-data",
            "arn:aws:secretsmanager:us-east-1:111122223333:secret:prod/db-password",
        ]
        rows = query(
            db,
            "MATCH (i:Identity {key: 'dev-priya'})-[h:HOLDS]->(c)-[a:AUTHENTICATES_AS]->(p) "
            "RETURN c.key AS cred, p.key AS principal, a.evidence AS ev",
        )
        assert rows == [
            {
                "cred": "priya-aws-cli",
                "principal": "arn:aws:iam::111122223333:user/priya",
                "ev": rows[0]["ev"],
            }
        ]
        ev = query(
            db,
            "MATCH (e:Evidence {key: $k}) RETURN e.file AS f, e.line AS l",
            {"k": rows[0]["ev"][0]},
        )
        assert ev == [{"f": "identities.yml", "l": 11}]
        flows = query(db, "MATCH (f:IntendedFlow) RETURN f.key AS k, f.verdict AS v ORDER BY k")
        assert [f["k"] for f in flows] == [
            "deploy-api",
            "lena-reads-customers",
            "preview-exec-role",
            "preview-functions",
            "preview-smoke-test",
            "preview-upload",
            "prod-api-reads-customers",
            "prod-api-reads-db-password",
        ]
        assert {f["v"] for f in flows} == {"reachable"}


def test_rescan_replaces_store(acme, tmp_path):
    out = tmp_path / "acme.rl"
    first = run_scan(acme, out).counts
    second = run_scan(acme, out).counts
    assert first == second


def test_readonly_open_leaves_the_store_bytes_unchanged(acme, tmp_path):
    out = tmp_path / "acme.rl"
    run_scan(acme, out)
    before = hashlib.sha256(out.read_bytes()).hexdigest()
    with open_store(out, readonly=True) as db:
        assert query(db, "MATCH (f:Finding) RETURN count(f) AS n")[0]["n"] == 13
    assert hashlib.sha256(out.read_bytes()).hexdigest() == before
    assert list(tmp_path.iterdir()) == [out]
