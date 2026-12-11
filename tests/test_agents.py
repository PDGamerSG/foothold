import json
import shutil
from pathlib import Path

import pytest

from foothold.fixes.verify import plan_fix
from foothold.gate import check
from foothold.scan import run_scan
from foothold.scouts.agents import package_of

MCP = Path("repos") / "acme-api" / ".mcp.json"
ORIGINAL_TEN = {
    "F-5b7793",
    "F-5d572c",
    "F-66d765",
    "F-b45797",
    "F-04cdb9",
    "F-f92f3c",
    "F-088e2e",
    "F-1a552d",
    "F-9336b3",
    "F-cd9f86",
}


@pytest.fixture
def copy(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    return root


def _maintainer(result):
    return [f for f in result.findings if f.foothold["key"].startswith("maintainer:mcp:")]


def test_unpinned_mcp_server_gives_its_maintainer_a_path_to_customer_data(acme, tmp_path):
    result = run_scan(acme, tmp_path / "a.rl")
    hit = [f for f in _maintainer(result) if f.jewel["name"] == "acme-prod-customer-data"]
    assert len(hit) == 1
    assert hit[0].verdict == "reachable"
    assert [h.type for h in hit[0].hops] == [
        "CAN_RUN_CODE_IN",
        "HOLDS",
        "AUTHENTICATES_AS",
        "ALLOWED",
    ]
    assert "agent" in hit[0].layers
    assert hit[0].hops[0].evidence
    assert not hit[0].model_dependent


def test_outsider_started_ci_agent_is_reported_as_model_dependent(acme, tmp_path):
    result = run_scan(acme, tmp_path / "a.rl")
    hit = [
        f
        for f in result.findings
        if f.foothold["key"] == "github:anyone" and any(h.type == "CAN_INSTRUCT" for h in f.hops)
    ]
    assert hit and all(f.verdict == "unknown" and f.model_dependent for f in hit)
    assert "injected text" in hit[0].hops[0].detail
    assert [h.type for h in hit[0].hops] == [
        "CAN_INSTRUCT",
        "RUNS_IN",
        "ASSUMES_VIA_OIDC",
        "ALLOWED",
    ]


def test_model_dependent_routes_never_merge_into_exact_findings(acme, tmp_path):
    result = run_scan(acme, tmp_path / "a.rl")
    exact = {f.id: f for f in result.findings if not f.model_dependent}
    assert all(h.type != "CAN_INSTRUCT" for f in exact.values() for h in f.hops)
    # any GitHub user still reaches the password through the preview job, as before
    assert exact["F-b45797"].verdict == "reachable" and exact["F-b45797"].alternatives == 1


def test_pinned_server_writes_no_maintainer_path(copy, tmp_path):
    cfg = copy / MCP
    cfg.write_text(
        cfg.read_text().replace("@example-mcp/aws-helper", "@example-mcp/aws-helper@1.4.2")
    )
    result = run_scan(copy, tmp_path / "b.rl")
    assert not _maintainer(result)


def test_the_original_ten_findings_are_unchanged(acme, tmp_path):
    result = run_scan(acme, tmp_path / "a.rl")
    assert ORIGINAL_TEN <= {f.id for f in result.findings}


def test_gated_ci_agent_is_not_an_outsider_path(copy, tmp_path):
    wf = copy / "repos" / "acme-web" / ".github" / "workflows" / "triage.yml"
    wf.write_text(wf.read_text().replace('          allowed_non_write_users: "*"\n', ""))
    result = run_scan(copy, tmp_path / "b.rl")
    assert not [f for f in result.findings if f.model_dependent]


def test_agent_reading_public_issues_with_a_credential_is_a_toxic_flow(copy, tmp_path):
    agents = copy / "agents"
    agents.mkdir()
    (agents / "lena-claude.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "github": {
                        "command": "npx",
                        "args": ["-y", "@modelcontextprotocol/server-github@2025.4.8"],
                    }
                }
            },
            indent=2,
        )
    )
    ident = copy / "identities.yml"
    ident.write_text(
        ident.read_text().replace(
            "        works_on: [acme/api]\n",
            "        config: agents/lena-claude.json\n        works_on: [acme/api]\n",
        )
    )
    result = run_scan(copy, tmp_path / "b.rl")
    hit = [f for f in result.findings if f.model_dependent and f.hops[0].type == "CAN_INSTRUCT"]
    toxic = [f for f in hit if f.hops[1].type == "CONNECTS_TO"]
    assert toxic and toxic[0].jewel["name"] == "acme-prod-customer-data"
    assert toxic[0].verdict == "unknown"


def _tmp():
    import tempfile

    return Path(tempfile.mkdtemp()) / "scan.rl"


def test_fix_for_the_maintainer_path_takes_the_credential_away(acme):
    finding = next(
        f
        for f in run_scan(acme, _tmp()).findings
        if f.foothold["key"].startswith("maintainer:mcp:")
    )
    plan = plan_fix(acme, finding.id)
    assert plan.best is not None and plan.best.status == "accepted"
    assert plan.best.candidate.id == "remove-mcp-env:AWS_PROFILE@aws-docs"
    assert plan.best.keeps_intended
    rejected = [r for r in plan.results if r.broken_flows]
    assert all("lena-reads-customers" in r.broken_flows for r in rejected)


def test_fix_for_the_ci_agent_restores_the_write_access_gate(acme):
    finding = next(f for f in run_scan(acme, _tmp()).findings if f.model_dependent)
    plan = plan_fix(acme, finding.id)
    ids = {r.candidate.id for r in plan.results if r.status == "accepted"}
    assert "agent-gate:allowed_non_write_users@acme/web:triage.yml#triage" in ids
    assert "drop-id-token:acme/web:triage.yml#triage" in ids


@pytest.mark.parametrize(
    ("command", "args", "expected"),
    [
        ("npx", ["-y", "@example-mcp/aws-helper"], ("@example-mcp/aws-helper", False)),
        ("npx", ["-y", "@example-mcp/aws-helper@latest"], ("@example-mcp/aws-helper", False)),
        ("npx", ["-y", "@example-mcp/aws-helper@^1.4"], ("@example-mcp/aws-helper", False)),
        ("npx", ["-y", "@example-mcp/aws-helper@1.4.2"], ("@example-mcp/aws-helper", True)),
        ("bunx", ["server-x@2.0.0"], ("server-x", True)),
        ("uvx", ["mcp-server-fetch"], ("mcp-server-fetch", False)),
        ("uvx", ["mcp-server-fetch==2025.4.7"], ("mcp-server-fetch", True)),
        ("pipx", ["run", "mcp-server-fetch"], ("mcp-server-fetch", False)),
        ("node", ["server.js"], None),
    ],
)
def test_package_and_pin_are_read_from_the_command(command, args, expected):
    assert package_of(command, args) == expected


def test_gate_denies_adding_an_unpinned_server_with_a_cloud_profile(copy):
    target = copy / MCP
    content = target.read_text()
    target.unlink()
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": str(target), "content": content},
    }
    result = check(copy, event)
    assert result.decision == "deny"
    assert "Maintainer of @example-mcp/aws-helper" in result.reason


def test_gate_allows_a_pinned_server_without_a_credential(copy):
    target = copy / MCP
    target.unlink()
    content = json.dumps(
        {"mcpServers": {"docs": {"command": "npx", "args": ["-y", "@example-mcp/docs@1.0.0"]}}}
    )
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": str(target), "content": content},
    }
    assert check(copy, event).decision == "none"


def test_a_reader_that_can_also_send_completes_the_lethal_trifecta(copy, tmp_path):
    from foothold import queries
    from foothold.store import open_store

    agents = copy / "agents"
    agents.mkdir()
    (agents / "lena-claude.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "github": {
                        "command": "npx",
                        "args": ["-y", "@modelcontextprotocol/server-github@2025.4.8"],
                    }
                }
            },
            indent=2,
        )
    )
    ident = copy / "identities.yml"
    ident.write_text(
        ident.read_text().replace(
            "        works_on: [acme/api]\n",
            "        config: agents/lena-claude.json\n        works_on: [acme/api]\n",
        )
    )
    store = tmp_path / "t.rl"
    result = run_scan(copy, store)
    toxic = [
        f
        for f in result.findings
        if f.model_dependent
        and f.hops[0].type == "CAN_INSTRUCT"
        and f.hops[1].type == "CONNECTS_TO"
    ]
    assert toxic and "lethal trifecta" in toxic[0].hops[0].detail
    assert "issues, comments and pull requests" in toxic[0].hops[0].detail
    with open_store(store, readonly=True) as db:
        rows = queries.run(db, "lethal-trifecta")
    assert [r["agent"] for r in rows] == ["lena-claude-code"]
    assert rows[0]["reads_untrusted"] == ["github"] and rows[0]["sends_out"] == ["github"]
    assert "acme-prod-customer-data" in rows[0]["crown_jewels"]
    from foothold import policies

    with open_store(store, readonly=True) as db:
        (result,) = policies.run(db, policies.select([], ["agent-lethal-trifecta"]))
    assert result.status == "fail"
    assert result.violations[0]["subject"] == "lena-claude-code"
    assert "sends out through github" in result.violations[0]["detail"]


def test_repo_scan_flags_unsandboxed_ci_agents_and_their_output_in_shell():
    from foothold.repo_scan import scan_workflows

    data = Path(__file__).parent / "data" / "agent_ci"
    files = {f".github/workflows/{p.name}": p.read_text() for p in sorted(data.glob("*.yml"))}
    result = scan_workflows("example-org/app", files)
    unsafe = [c for c in result["checks"] if c["id"] == "agent-unsandboxed"]
    by_file = {c["file"].rsplit("/", 1)[-1]: c for c in unsafe}
    # Outsiders can instruct the triage agent, so its missing guard rails are high.
    assert by_file["triage.yml"]["severity"] == "high"
    assert "--dangerously-skip-permissions" in by_file["triage.yml"]["detail"]
    assert by_file["review.yml"]["severity"] == "medium"
    assert "sandbox: danger-full-access" in by_file["review.yml"]["detail"]
    # A narrow Bash(npm test) allow-list is not flagged.
    assert len(unsafe) == 2
    shell = [c for c in result["checks"] if c["id"] == "agent-output-to-shell"]
    assert len(shell) == 1 and shell[0]["line"] == 18 and shell[0]["severity"] == "high"
