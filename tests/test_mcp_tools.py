import asyncio
import importlib.util
import json
import shutil
import sys

import pytest
from conftest import ROOT

from foothold import mcp_tools
from foothold.cli import main
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"
PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'


@pytest.fixture
def db():
    with open_store(STORE, readonly=True) as handle:
        yield handle


def test_list_paths_names_every_finding_with_its_route(db):
    rows = mcp_tools.list_paths(db)
    assert len(rows) == 13
    first = next(r for r in rows if r["id"] == "F-5b7793")
    assert (
        first["route"][0] == "Any GitHub user" and first["route"][-1] == "acme-prod-customer-data"
    )
    assert {r["id"] for r in mcp_tools.list_paths(db, to="db-password")} < {r["id"] for r in rows}


def test_explain_path_gives_evidence_with_file_and_line_on_every_hop(db):
    out = mcp_tools.explain_path(db, "F-5b7793")
    assert len(out["hops"]) == 4
    for hop in out["hops"]:
        assert hop["evidence"] and all(e["file"] and e["line"] for e in hop["evidence"])


def test_explain_path_refuses_an_unknown_finding(db):
    with pytest.raises(ValueError, match="no finding F-000000"):
        mcp_tools.explain_path(db, "F-000000")


def test_choke_points_and_blast_radius_and_reverse_reach(db):
    assert mcp_tools.choke_points(db, 2)[0]["routes"] == 12
    assert len(mcp_tools.choke_points(db, 2)) == 2
    blast = mcp_tools.blast_radius(db, "sam-github")
    assert "acme-prod-customer-data" in {r["node"] for r in blast["reach"]}
    reach = mcp_tools.who_can_reach(db, "db-password")
    assert "github:anyone" in {r["key"] for r in reach["reach"]}


def test_tested_fixes_come_with_what_they_close_and_break(db):
    fixes = mcp_tools.tested_fixes(db, "F-5b7793")
    best = next(f for f in fixes if f["best"])
    assert best["status"] == "accepted" and best["breaks"] == []
    assert set(best["closes"]) == {"F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"}
    assert best["patch"].startswith("--- ")
    assert any(f["breaks"] for f in fixes)


def test_run_cypher_reads_and_refuses_writes(db):
    assert mcp_tools.run_cypher(db, "MATCH (f:Finding) RETURN count(f) AS n") == [{"n": 13}]
    with pytest.raises(RuntimeError):
        mcp_tools.run_cypher(db, "CREATE (:Finding {key: 'x'})")


def test_check_edit_denies_widening_pass_role(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    authz = root / "aws" / "authz.json"
    text = authz.read_text()
    authz.write_text(text.replace(PASS_ROLE, NO_PASS_ROLE))
    out = mcp_tools.check_edit(root, "aws/authz.json", text)
    assert out["decision"] == "deny"
    # Four paths open, and Priya gets new routes on two paths she already had.
    assert out["opened"] == ["F-04cdb9", "F-1a552d", "F-5b7793", "F-b45797", "F-cd9f86", "F-f92f3c"]
    assert out["broken_flows"] == []
    assert authz.read_text() != text  # the real file is untouched


def test_check_edit_leaves_a_safe_edit_alone(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    notes = (root / "foothold.yml").read_text() + "# reviewed\n"
    assert mcp_tools.check_edit(root, "foothold.yml", notes)["decision"] == "none"


def test_check_patch_reports_what_a_patch_closes_and_opens(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    authz = root / "aws" / "authz.json"
    text = authz.read_text()
    fixed = text.replace(PASS_ROLE, NO_PASS_ROLE)
    removal = _diff("aws/authz.json", text, fixed)
    out = mcp_tools.check_patch(root, removal)
    assert out["closed"] == ["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"]
    assert out["decision"] == "deny" and out["broken_flows"]  # preview deploys need PassRole
    authz.write_text(fixed)
    back = mcp_tools.check_patch(root, _diff("aws/authz.json", fixed, text))
    assert back["decision"] == "deny"
    assert back["opened"] == sorted(out["closed"] + ["F-1a552d", "F-cd9f86"])
    assert authz.read_text() == fixed  # the real file is untouched
    assert mcp_tools.check_patch(root, "not a patch")["decision"] == "error"


def _diff(rel, before, after):
    import difflib

    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        f"a/{rel}",
        f"b/{rel}",
    )
    return "".join(lines)


def test_print_config_starts_this_python_with_the_store(capsys):
    assert main(["mcp", str(STORE), "--input", "fixtures/acme", "--print-config"]) == 0
    server = json.loads(capsys.readouterr().out)["mcpServers"]["foothold"]
    assert server["command"] == sys.executable
    assert server["args"][:3] == ["-m", "foothold", "mcp"] and "--input" in server["args"]


@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="mcp extra not installed")
def test_server_lists_its_tools_over_stdio():
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "foothold", "mcp", str(STORE), "--input", str(ROOT / "fixtures" / "acme")],
    )

    async def talk():
        async with Client(params) as client:
            tools = await client.list_tools()
            result = await client.call_tool("explain_path", {"finding_id": "F-5b7793"})
            return tools, result

    tools, result = asyncio.run(talk())
    names = {t.name for t in tools.tools}
    assert names == {
        "list_paths",
        "explain_path",
        "choke_points",
        "blast_radius",
        "who_can_reach",
        "tested_fixes",
        "check_policies",
        "pulse",
        "run_cypher",
        "check_edit",
        "check_patch",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools.tools)
    assert not result.is_error
    body = result.structured_content or json.loads(result.content[0].text)
    assert body["id"] == "F-5b7793" and len(body["hops"]) == 4


@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="mcp extra not installed")
def test_tool_errors_reach_the_client_in_words():
    from mcp import Client

    from foothold.mcp_server import build

    server, close = build(STORE, ROOT / "fixtures" / "acme", remote=True)

    async def talk():
        async with Client(server) as client:
            unknown = await client.call_tool("explain_path", {"finding_id": "F-000000"})
            write = await client.call_tool("run_cypher", {"cypher": "CREATE (:X)"})
            outside = await client.call_tool(
                "check_edit", {"file_path": "/etc/hosts", "new_content": "x"}
            )
            return unknown, write, outside

    try:
        unknown, write, outside = asyncio.run(talk())
    finally:
        close()
    assert unknown.is_error and "no finding F-000000" in unknown.content[0].text
    assert write.is_error and "read-only" in write.content[0].text
    assert outside.is_error and "relative to the input folder" in outside.content[0].text
