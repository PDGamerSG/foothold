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


def test_relate_cli_from_another_minor_release_is_named():
    from foothold.store import relate_cli_mismatch

    assert relate_cli_mismatch("Relate v1.5.3\nLicense: Apache 2.0", "1.5.0") is None
    newer = relate_cli_mismatch("Relate v1.6.0", "1.5.0")
    assert newer and "v1.6.0, newer than relate-db 1.5.0" in newer
    assert "older" in relate_cli_mismatch("Relate v1.4.0", "1.5.0")
    assert "cannot read" in relate_cli_mismatch("relate (dev build)", "1.5.0")


def _fake_relate(tmp_path, version):
    """A relate CLI stand-in that reports a version and records how serve was called."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "relate-args.json"
    script = bin_dir / "relate"
    script.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = "--version" ]; then echo "Relate v{version}"; exit 0; fi\n'
        f"python3 -c 'import json,sys; json.dump(sys.argv[1:], open(sys.argv[1], \"w\"))' "
        f'"{log}" "$@"\n'
    )
    script.chmod(0o755)
    return bin_dir, log


def test_serve_gives_a_newer_relate_cli_a_copy_of_the_store(setup, tmp_path, monkeypatch):
    _, store, _ = setup
    bin_dir, log = _fake_relate(tmp_path, "1.6.0")
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    assert main(["serve", str(store)]) == 0
    args = json.loads(log.read_text())[1:]
    served = args[args.index("--database") + 1]
    assert served != str(store.resolve()) and served.endswith(store.name)
    assert "--read-only" in args


# ---- Sarvam -------------------------------------------------------------------------


class FakeSarvam:
    """Plays back chat-completions responses and records each request body."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def __call__(self, body):
        self.requests.append(json.loads(json.dumps(body)))
        return self.responses.pop(0)


def reply(content=None, calls=None, model="sarvam-105b"):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    return {"model": model, "choices": [{"index": 0, "message": message}]}


def call(name, args, id_="c1"):
    return {
        "id": id_,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def test_sarvam_tests_proposals_then_answers_under_a_schema(setup):
    from foothold.agent import decide_with_sarvam

    acme, store, plan = setup
    edit = {
        "title": "Drop PassRole from gha-preview",
        "rationale": "smallest edit",
        "file": "aws/authz.json",
        "pointer": REMOVE_PASSROLE,
        "value_json": "",
        "remove": True,
    }
    decision = {
        "recommended": PR_FIX,
        "summary": "Fix the trigger.",
        "claims": [
            {"text": "Fork code runs with the OIDC token.", "cites": [OUTSIDER]},
            {"text": "Invented.", "cites": ["ev:nope"]},
        ],
        "rejected": [],
    }
    post = FakeSarvam(
        [
            reply(calls=[call("test_json_edit", edit)]),
            reply("I have what I need."),
            reply("<think>weighing</think>\n```json\n" + json.dumps(decision) + "\n```"),
        ]
    )
    d = asyncio.run(decide_with_sarvam(plan, acme, store, post=post, relate_command=None))
    assert d.recommended == PR_FIX and d.decided_by == "sarvam:sarvam-105b"
    assert d.dropped_claims == 1 and [p.status for p in d.proposals] == ["breaks-intended"]

    first, second, last = post.requests
    assert first["messages"][0]["role"] == "system"
    assert {t["function"]["name"] for t in first["tools"]} == {"test_json_edit", "test_line_edit"}
    tool_msg = second["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
    assert json.loads(tool_msg["content"])["status"] == "breaks-intended"
    assert last["response_format"]["type"] == "json_schema" and "tools" not in last


def test_sarvam_cannot_recommend_an_unverified_fix(setup):
    from foothold.agent import decide_with_sarvam

    acme, store, plan = setup
    bad = {"recommended": "made-up", "summary": "x", "claims": [], "rejected": []}
    post = FakeSarvam([reply("done"), reply(json.dumps(bad))])
    d = asyncio.run(decide_with_sarvam(plan, acme, store, post=post, relate_command=None))
    assert d.recommended == plan.best.candidate.id
    assert "Sarvam recommended 'made-up'" in d.notes[0]


def test_sarvam_garbage_keeps_rules_decision(setup):
    from foothold.agent import decide_with_sarvam

    acme, store, plan = setup
    post = FakeSarvam([reply("done"), reply("no JSON here")])
    d = asyncio.run(decide_with_sarvam(plan, acme, store, post=post, relate_command=None))
    assert d.decided_by == "rules" and "not valid JSON" in d.notes[0]


def test_sarvam_post_sends_the_key_header_and_hides_it_in_errors():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from foothold.agent import SarvamError, sarvam_post

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server API
            seen["key"] = self.headers.get("api-subscription-key")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status = 200 if seen["body"].get("model") == "ok" else 429
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply("hi")).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
        post = sarvam_post("test-key-123", url=url, timeout=5)
        out = asyncio.run(post({"model": "ok", "messages": []}))
        assert out["choices"][0]["message"]["content"] == "hi"
        assert seen["key"] == "test-key-123"
        with pytest.raises(SarvamError) as err:
            asyncio.run(post({"model": "busy", "messages": []}))
        assert "429" in str(err.value) and "test-key-123" not in str(err.value)
    finally:
        server.shutdown()


def test_fix_with_sarvam_and_no_key_keeps_rules(monkeypatch, capsys, request):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    acme = request.config.rootpath / "fixtures" / "acme"
    code = main(["fix", str(acme), OUTSIDER, "--agent", "--provider", "sarvam", "--json"])
    assert code == 0
    out = capsys.readouterr().out
    assert "no Sarvam credentials (set SARVAM_API_KEY)" in out
