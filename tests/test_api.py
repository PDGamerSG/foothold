import hashlib
import importlib.util
import threading

import pytest
from conftest import ROOT

from foothold.cli import main
from foothold.store import open_store
from foothold.worker import StoreWorker

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("starlette") is None, reason="api extra not installed"
)

STORE = ROOT / "stores" / "acme.rl"
HISTORY = ROOT / "stores" / "acme-history.rl"
API = "/api/v1"


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def client():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    app = create_app(STORE, history=HISTORY, origins=["https://demo.example"])
    with TestClient(app) as c:
        yield c


def test_index_lists_every_endpoint_and_openapi_describes_them(client):
    index = client.get(API).json()
    assert index["store"]["sha256"] == _sha(STORE)
    listed = {(e["method"], e["path"]) for e in index["endpoints"]}
    spec = client.get(f"{API}/openapi.json").json()
    assert spec["openapi"].startswith("3.1")
    described = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    assert listed == described
    assert ("GET", f"{API}/paths/{{id}}") in listed


def test_scan_counts_match_the_store(client):
    scan = client.get(f"{API}/scan").json()
    assert scan["input"] == "acme"
    assert scan["counts"]["findings"] == 13
    assert scan["counts"]["findings_by_verdict"] == {
        "reachable": 12,
        "unknown": 1,
        "unreachable": 0,
    }
    assert scan["has_plan"] is True
    with open_store(STORE, readonly=True) as db:
        assert scan["counts"]["nodes"] == db.node_count()
    assert any("aws/authz.json" in s for s in scan["scope"])


def test_paths_filter_and_one_path_carries_file_and_line_evidence(client):
    paths = client.get(f"{API}/paths").json()
    assert paths["count"] == 13
    unknown = client.get(f"{API}/paths", params={"verdict": "unknown"}).json()["paths"]
    assert [p["verdict"] for p in unknown] == ["unknown"]
    to_secret = client.get(f"{API}/paths", params={"to": "db-password"}).json()["paths"]
    assert to_secret and all(p["jewel"] == "db-password" for p in to_secret)

    one = client.get(f"{API}/paths/F-5b7793").json()
    assert one["id"] == "F-5b7793" and len(one["hops"]) == 4
    assert all(h["evidence"] and h["evidence"][0]["line"] for h in one["hops"])


def test_unknown_things_are_json_errors(client):
    r = client.get(f"{API}/paths/F-000000")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.get(f"{API}/no-such-endpoint")
    assert r.status_code == 404 and "error" in r.json()
    r = client.get(f"{API}/paths", params={"verdict": "maybe"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_parameter"
    r = client.get(f"{API}/choke-points", params={"limit": "1000"})
    assert r.status_code == 400
    r = client.get(f"{API}/blast-radius")
    assert r.status_code == 400 and r.json()["error"]["code"] == "missing_parameter"
    r = client.post(f"{API}/scan")
    assert r.status_code == 405 and r.json()["error"]["code"] == "method_not_allowed"


def test_fixes_choke_points_blast_radius_and_reach(client):
    fixes = client.get(f"{API}/paths/F-5b7793/fixes").json()["fixes"]
    best = next(f for f in fixes if f["best"])
    assert best["patch"].startswith("--- ") and "F-5b7793" in best["closes"]

    rows = client.get(f"{API}/choke-points", params={"limit": 2}).json()["rows"]
    assert len(rows) == 2 and rows[0]["routes"] >= rows[1]["routes"]
    edges = client.get(f"{API}/choke-points", params={"by": "edges"}).json()
    assert edges["by"] == "edges" and edges["rows"][0]["type"]

    blast = client.get(f"{API}/blast-radius", params={"node": "sam-github"}).json()
    assert blast["start"]["key"] == "sam-github"
    assert any(r["crown_jewel"] for r in blast["reach"])

    reach = client.get(f"{API}/who-can-reach", params={"jewel": "acme-prod-customer-data"}).json()
    assert reach["jewel"]["key"] == "arn:aws:s3:::acme-prod-customer-data"
    assert any(r["node"] == "gha-preview" for r in reach["reach"])


def test_every_named_query_runs_from_its_example_url(client):
    catalog = client.get(f"{API}/queries").json()["queries"]
    assert {q["name"] for q in catalog} >= {"choke-points", "ranked-routes", "search-evidence"}
    for q in catalog:
        assert q["example"], q["name"]
        r = client.get(q["example"])
        assert r.status_code == 200, (q["name"], r.text)
        assert r.json()["cypher"] == q["cypher"]
    r = client.get(f"{API}/queries/ranked-routes")
    assert r.status_code == 400 and "foothold" in r.json()["error"]["message"]
    assert client.get(f"{API}/queries/drop-everything").status_code == 404


def test_plan_graph_and_report(client):
    from foothold.view import collect

    plan = client.get(f"{API}/plan").json()
    assert plan["verified"] is True and plan["steps"]
    graph = client.get(f"{API}/graph").json()
    keys = {n["key"] for n in graph["nodes"]}
    assert all(e["src"] in keys and e["dst"] in keys for e in graph["edges"])
    report = client.get(f"{API}/report").json()
    with open_store(STORE, readonly=True) as db, open_store(HISTORY, readonly=True) as hdb:
        expected = collect(db, hdb)
    assert report["scan"] == expected["scan"]
    assert [f["id"] for f in report["findings"]] == [f["id"] for f in expected["findings"]]
    assert report["history"] == expected["history"]


def test_access_review_in_three_formats(client):
    as_json = client.get(f"{API}/access-review").json()
    assert as_json["jewels"]
    csv = client.get(f"{API}/access-review", params={"format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.splitlines()[0].startswith("jewel,kind,node")
    md = client.get(f"{API}/access-review", params={"format": "markdown"})
    assert md.headers["content-type"].startswith("text/markdown") and md.text.startswith("#")


def test_history_endpoints(client):
    revs = client.get(f"{API}/history").json()["revisions"]
    assert revs and all("open" in r for r in revs)
    events = client.get(f"{API}/history/F-fb6a4f").json()["events"]
    assert events[0]["event"] == "first seen"


def test_history_is_a_404_without_a_history_store():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE)) as c:
        r = c.get(f"{API}/history")
        assert r.status_code == 404 and r.json()["error"]["code"] == "no_history"
        assert c.get(API).json()["history"] is None


def test_get_answers_carry_an_etag_and_revalidate(client):
    first = client.get(f"{API}/scan")
    tag = first.headers["etag"]
    assert client.get(f"{API}/scan").headers["etag"] == tag
    assert client.get(f"{API}/scan", headers={"If-None-Match": tag}).status_code == 304
    assert client.get(f"{API}/paths", params={"verdict": "unknown"}).headers["etag"] != tag
    assert "etag" not in client.get(f"{API}/health").headers


def test_cors_answers_only_the_listed_origin(client):
    ok = client.get(f"{API}/scan", headers={"Origin": "https://demo.example"})
    assert ok.headers["access-control-allow-origin"] == "https://demo.example"
    other = client.get(f"{API}/scan", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


def test_serving_never_changes_the_store_bytes():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    before = _sha(STORE), _sha(HISTORY)
    with TestClient(create_app(STORE, history=HISTORY)) as c:
        for path in ("/scan", "/paths", "/report", "/history", "/access-review"):
            assert c.get(API + path).status_code == 200
    assert (_sha(STORE), _sha(HISTORY)) == before


def test_worker_answers_calls_from_any_thread():
    worker = StoreWorker(STORE)
    try:
        out = []

        def ask():
            out.append(worker.run(lambda db: db.node_count()))

        threads = [threading.Thread(target=ask) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(set(out)) == 1 and out[0] > 0
        with pytest.raises(LookupError):
            worker.run(lambda db: None, store="history")
    finally:
        worker.close()


def test_api_command_refuses_a_missing_store(tmp_path, capsys):
    assert main(["api", str(tmp_path / "missing.rl")]) == 2
    assert "no store" in capsys.readouterr().err
