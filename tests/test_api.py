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


PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'


@pytest.fixture
def checker(acme, tmp_path):
    """An API over a copy of the inputs in which gha-preview cannot pass any role."""
    import shutil

    from starlette.testclient import TestClient

    from foothold.api import create_app

    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    authz = root / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    with TestClient(create_app(STORE, input_dir=root)) as c:
        yield c, root


def _unified(rel, before, after):
    import difflib

    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            f"a/{rel}",
            f"b/{rel}",
        )
    )


def test_check_endpoints_exist_only_with_an_input_folder(client):
    paths = {e["path"] for e in client.get(API).json()["endpoints"]}
    assert f"{API}/check-edit" not in paths
    r = client.post(f"{API}/check-edit", json={"file_path": "x", "new_content": ""})
    assert r.status_code == 404


def test_inputs_lists_and_serves_only_files_the_scan_reads(checker):
    c, root = checker
    files = {f["path"] for f in c.get(f"{API}/inputs").json()["files"]}
    assert {
        "aws/authz.json",
        "identities.yml",
        "repos/acme-web/.github/workflows/preview.yml",
    } <= files
    assert "repos/acme-api/.mcp.json" in files
    body = c.get(f"{API}/inputs/aws/authz.json")
    assert body.status_code == 200 and body.text == (root / "aws" / "authz.json").read_text()
    (root / "NOTES.md").write_text("not an input\n")
    assert c.get(f"{API}/inputs/NOTES.md").status_code == 404
    assert c.get(f"{API}/inputs/..%2F..%2Fpyproject.toml").status_code in (400, 404)


def test_check_edit_denies_an_edit_that_opens_paths(checker):
    c, root = checker
    authz = root / "aws" / "authz.json"
    before = authz.read_text()
    r = c.post(
        f"{API}/check-edit",
        json={"file_path": "aws/authz.json", "old_string": NO_PASS_ROLE, "new_string": PASS_ROLE},
    )
    assert r.status_code == 200
    out = r.json()
    assert out["decision"] == "deny"
    assert {o["id"] for o in out["opened"]} == {"F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"}
    # The edit also gives Priya new routes to two findings she already had.
    assert out["regressions"] == [
        "F-04cdb9",
        "F-1a552d",
        "F-5b7793",
        "F-b45797",
        "F-cd9f86",
        "F-f92f3c",
    ]
    assert all(" → " in o["route"] for o in out["opened"])
    assert out["files"] == {"checked": ["aws/authz.json"], "ignored": []}
    assert authz.read_text() == before

    whole = c.post(
        f"{API}/check-edit",
        json={
            "file_path": "aws/authz.json",
            "new_content": before.replace(NO_PASS_ROLE, PASS_ROLE),
        },
    ).json()
    assert whole["regressions"] == out["regressions"]


def test_check_edit_ignores_other_files_and_refuses_bad_bodies(checker):
    c, _ = checker
    out = c.post(f"{API}/check-edit", json={"file_path": "NOTES.md", "new_content": "hi"}).json()
    assert out["decision"] == "none" and out["files"] == {"checked": [], "ignored": ["NOTES.md"]}
    for body, code in [
        ({"file_path": "/etc/passwd", "new_content": "x"}, 400),
        ({"file_path": "../x", "new_content": "x"}, 400),
        ({"file_path": "aws/authz.json"}, 400),
        ({"file_path": "aws/authz.json", "old_string": "nope", "new_string": "x"}, 422),
        ([1, 2], 400),
    ]:
        r = c.post(f"{API}/check-edit", json=body)
        assert r.status_code == code, (body, r.text)
        assert "error" in r.json()
    r = c.post(f"{API}/check-edit", content=b"{", headers={"Content-Type": "application/json"})
    assert r.status_code == 400
    big = {"file_path": "foothold.yml", "new_content": "x" * (300 * 1024)}
    assert c.post(f"{API}/check-edit", json=big).status_code == 413


def test_check_patch_reports_opened_and_closed_paths(checker):
    c, root = checker
    authz = root / "aws" / "authz.json"
    text = authz.read_text()
    widen = _unified("aws/authz.json", text, text.replace(NO_PASS_ROLE, PASS_ROLE))
    out = c.post(f"{API}/check-patch", json={"patch": widen}).json()
    assert out["decision"] == "deny" and len(out["opened"]) == 4
    assert authz.read_text() == text

    bad = c.post(f"{API}/check-patch", json={"patch": "not a diff"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "cannot_apply"
    assert c.post(f"{API}/check-patch", json={}).status_code == 400


def test_the_stored_plan_patch_closes_every_planned_path(acme):
    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE, input_dir=acme)) as c:
        plan = c.get(f"{API}/plan").json()
        out = c.post(f"{API}/check-patch", json={"patch": plan["patch"]}).json()
    assert out["decision"] == "none" and not out["opened"] and not out["broken_flows"]
    assert sorted(o["id"] for o in out["closed"]) == sorted(plan["closed"])


def test_checks_wait_their_turn_and_say_when_busy(checker, monkeypatch):
    import asyncio

    from foothold import api

    c, _ = checker
    monkeypatch.setattr(api, "CHECK_WAIT", 0.05)
    c.app.state.context.checks = asyncio.Semaphore(0)  # every slot is taken
    r = c.post(f"{API}/check-edit", json={"file_path": "foothold.yml", "new_content": "x"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "busy"


MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _rpc(c, method, params=None, id_=1):
    body = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        body["params"] = params
    r = c.post("/foothold/mcp", headers=MCP_HEADERS, json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="mcp not installed")
def test_foothold_mcp_answers_over_http_without_raw_cypher(acme):
    import json

    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE, input_dir=acme)) as c:
        assert c.get(API).json()["mcp"] == "/foothold/mcp"
        tools = {t["name"]: t for t in _rpc(c, "tools/list")["result"]["tools"]}
        assert set(tools) == {
            "list_paths",
            "explain_path",
            "choke_points",
            "blast_radius",
            "who_can_reach",
            "tested_fixes",
            "check_policies",
            "pulse",
            "check_edit",
            "check_patch",
        }
        assert all(t["annotations"]["readOnlyHint"] for t in tools.values())

        out = _rpc(
            c, "tools/call", {"name": "explain_path", "arguments": {"finding_id": "F-5b7793"}}
        )
        body = json.loads(out["result"]["content"][0]["text"])
        assert body["id"] == "F-5b7793" and len(body["hops"]) == 4

        bad = _rpc(c, "tools/call", {"name": "explain_path", "arguments": {"finding_id": "F-0"}})
        assert bad["result"]["isError"] and "no finding F-0" in bad["result"]["content"][0]["text"]

        outside = _rpc(
            c,
            "tools/call",
            {"name": "check_edit", "arguments": {"file_path": "/etc/hosts", "new_content": "x"}},
        )
        assert outside["result"]["isError"]
        assert "relative to the input folder" in outside["result"]["content"][0]["text"]


def test_without_mcp_nothing_answers_at_the_mcp_path():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE, mcp=False)) as c:
        assert c.get(API).json()["mcp"] is None
        assert c.post("/foothold/mcp", headers=MCP_HEADERS, json={}).status_code == 404


def test_a_host_allowlist_refuses_other_host_headers():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE, allowed_hosts=["testserver"], mcp=False)) as c:
        assert c.get(f"{API}/scan").status_code == 200
        assert c.get(f"{API}/scan", headers={"Host": "rebound.example"}).status_code == 400
