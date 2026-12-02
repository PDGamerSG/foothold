import asyncio
import importlib.util
import json
import shutil
from types import SimpleNamespace as NS

import pytest

from foothold.agent import decide_by_rules, decide_with_claude, record_decision
from foothold.cli import main
from foothold.fixes.record import record_plan
from foothold.fixes.verify import plan_fix
from foothold.scan import run_scan
from foothold.store import open_store, query

OUTSIDER = "F-5b7793"
PR_FIX = "pr-target-to-pr:acme/web:preview.yml#build"
REMOVE_PASSROLE = "/RoleDetailList/1/RolePolicyList/0/PolicyDocument/Statement/1/Action/2"


@pytest.fixture(scope="module")
def setup(tmp_path_factory, request):
    acme = request.config.rootpath / "fixtures" / "acme"
    store = tmp_path_factory.mktemp("agent") / "acme.rl"
    run_scan(acme, store)
    plan = plan_fix(acme, OUTSIDER)
    with open_store(store) as db:
        record_plan(db, plan)
    return acme, store, plan


class FakeClient:
    """Plays back scripted responses and records each request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = NS(messages=NS(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def tool_use(name, args, id_="t1"):
    return NS(type="tool_use", name=name, input=args, id=id_)


def turn(*blocks, stop="tool_use"):
    return NS(stop_reason=stop, content=list(blocks), model="claude-opus-5-5")


def answer(payload):
    return turn(NS(type="text", text=json.dumps(payload)), stop="end_turn")


def test_rules_decision_cites_the_cut_hop(setup):
    _, _, plan = setup
    d = decide_by_rules(plan)
    assert d.recommended == plan.best.candidate.id
    cut = next(h for h in plan.finding.hops if h.id == plan.best.candidate.hop)
    assert cut.id in d.claims[0].cites
    reasons = {r.candidate: r.reason for r in d.rejected}
    assert reasons["remove-action:iam:PassRole@gha-preview"].startswith("breaks intended flow")
    assert "fewer other paths" in reasons[PR_FIX]


def test_agent_proposals_are_verified_and_uncited_claims_dropped(setup):
    acme, store, plan = setup
    client = FakeClient(
        [
            turn(
                tool_use(
                    "test_json_edit",
                    {
                        "title": "Drop PassRole from gha-preview",
                        "rationale": "smallest edit",
                        "file": "aws/authz.json",
                        "pointer": REMOVE_PASSROLE,
                        "value_json": "",
                        "remove": True,
                    },
                )
            ),
            answer(
                {
                    "recommended": PR_FIX,
                    "summary": "Fix the trigger, the root cause.",
                    "claims": [
                        {"text": "The trigger runs fork code with secrets.", "cites": [OUTSIDER]},
                        {"text": "Made-up fact.", "cites": ["ev:does-not-exist"]},
                    ],
                    "rejected": [
                        {
                            "candidate": "proposal-1",
                            "reason": "breaks",
                            "cites": ["preview-exec-role"],
                        }
                    ],
                }
            ),
        ]
    )
    d = asyncio.run(decide_with_claude(plan, acme, store, client=client, relate_command=None))
    assert d.recommended == PR_FIX
    assert d.decided_by == "claude-opus-5-5"
    assert [c.text for c in d.claims] == ["The trigger runs fork code with secrets."]
    assert d.dropped_claims == 1
    assert [p.status for p in d.proposals] == ["breaks-intended"]
    assert d.proposals[0].broken_flows == ["preview-exec-role"]
    # The tool result told Claude what the verifier found.
    sent = client.requests[1]["messages"][-1]["content"][0]
    assert json.loads(sent["content"])["status"] == "breaks-intended"
    first = client.requests[0]
    assert first["output_config"]["format"]["type"] == "json_schema"
    assert {t["name"] for t in first["tools"]} == {"test_json_edit", "test_line_edit"}


def test_agent_cannot_recommend_an_unverified_fix(setup):
    acme, store, plan = setup
    client = FakeClient(
        [
            answer(
                {
                    "recommended": "remove-action:iam:PassRole@gha-preview",
                    "summary": "x",
                    "claims": [],
                    "rejected": [],
                }
            )
        ]
    )
    d = asyncio.run(decide_with_claude(plan, acme, store, client=client, relate_command=None))
    assert d.recommended == plan.best.candidate.id
    assert "did not accept" in d.notes[0]


def test_refusal_keeps_rules_decision(setup):
    acme, store, plan = setup
    client = FakeClient([turn(stop="refusal")])
    d = asyncio.run(decide_with_claude(plan, acme, store, client=client, relate_command=None))
    assert d.decided_by == "rules" and d.recommended == plan.best.candidate.id


@pytest.mark.skipif(shutil.which("relate") is None, reason="relate CLI not installed")
@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="agent extra not installed")
def test_agent_reads_graph_through_read_only_mcp(setup):
    acme, store, plan = setup
    client = FakeClient(
        [
            turn(tool_use("read_cypher", {"statement": "MATCH (f:Finding) RETURN f.key AS k"})),
            answer(
                {
                    "recommended": plan.best.candidate.id,
                    "summary": "s",
                    "claims": [],
                    "rejected": [],
                }
            ),
        ]
    )
    asyncio.run(decide_with_claude(plan, acme, store, client=client))
    names = {t["name"] for t in client.requests[0]["tools"]}
    assert names == {"read_cypher", "get_schema", "test_json_edit", "test_line_edit"}
    result = client.requests[1]["messages"][-1]["content"][0]
    assert OUTSIDER in result["content"]


def test_decision_is_recorded(setup, tmp_path):
    acme, store, plan = setup
    copy = tmp_path / "s.rl"
    shutil.copy(store, copy)
    record_decision(copy, decide_by_rules(plan))
    with open_store(copy) as db:
        rows = query(db, "MATCH (x:Fix {chosen: true}) RETURN x.candidate AS c")
        by = query(db, "MATCH (f:Finding {key: $k}) RETURN f.decided_by AS b", {"k": OUTSIDER})
    assert rows == [{"c": plan.best.candidate.id}]
    assert by == [{"b": "rules"}]


def test_serve_prints_read_only_config(tmp_path, capsys):
    assert main(["serve", str(tmp_path / "x.rl"), "--print-config"]) == 0
    config = json.loads(capsys.readouterr().out)
    args = config["mcpServers"]["foothold"]["args"]
    assert "--read-only" in args and args[-1] == "stdio"
