"""foothold gate --agent codex|gemini: the same check in each product's hook format."""

import io
import json
import shutil
from pathlib import Path

import pytest

from foothold.cli import main
from foothold.gate_adapters import codex_changes

PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'


@pytest.fixture
def inputs(acme: Path, tmp_path: Path) -> Path:
    """The fixture before a careless change: gha-preview cannot pass any role."""
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    authz = root / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    return root


def _run(agent, root, event, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    code = main(["gate", str(root), "--agent", agent])
    out = capsys.readouterr()
    return code, (json.loads(out.out) if out.out.strip() else None), out.err


def _codex_widen_patch() -> str:
    # The lines around the one statement that a careless edit widens.
    return "\n".join(
        [
            "*** Begin Patch",
            "*** Update File: aws/authz.json",
            "@@",
            '                   "lambda:CreateFunction",',
            '-                  "lambda:InvokeFunction"',
            '+                  "lambda:InvokeFunction",',
            '+                  "iam:PassRole"',
            "                 ],",
            "*** End Patch",
        ]
    )


def test_codex_patch_that_widens_pass_role_is_denied(inputs, monkeypatch, capsys):
    event = {
        "hook_event_name": "PreToolUse",
        "cwd": str(inputs),
        "tool_name": "apply_patch",
        "tool_input": {"command": _codex_widen_patch()},
    }
    code, out, _ = _run("codex", inputs, event, monkeypatch, capsys)
    assert code == 0
    decision = out["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"
    assert "F-5b7793" in decision["permissionDecisionReason"]


def test_codex_safe_patch_gets_no_decision(inputs, monkeypatch, capsys):
    patch = "\n".join(
        [
            "*** Begin Patch",
            "*** Add File: NOTES.md",
            "+reviewed",
            "*** Update File: foothold.yml",
            "@@",
            " org: acme",
            "+# reviewed",
            "*** End Patch",
        ]
    )
    event = {"cwd": str(inputs), "tool_name": "apply_patch", "tool_input": {"command": patch}}
    code, out, _ = _run("codex", inputs, event, monkeypatch, capsys)
    assert code == 0 and out is None


def test_codex_patch_parser_follows_the_grammar(tmp_path):
    (tmp_path / "a.txt").write_text("one\ntwo\nthree\n")
    (tmp_path / "gone.txt").write_text("x\n")
    patch = "\n".join(
        [
            "*** Begin Patch",
            "*** Update File: a.txt",
            "*** Move to: b.txt",
            "@@ one",
            "-two",
            "+2",
            " three",
            "*** Delete File: gone.txt",
            "*** Add File: new.txt",
            "+hello",
            "*** End Patch",
        ]
    )
    changes = {p.name: text for p, text in codex_changes(patch, str(tmp_path))}
    assert changes == {
        "a.txt": None,
        "b.txt": "one\n2\nthree\n",
        "gone.txt": None,
        "new.txt": "hello\n",
    }


def test_gemini_replace_that_widens_pass_role_is_denied(inputs, monkeypatch, capsys):
    event = {
        "hook_event_name": "BeforeTool",
        "cwd": str(inputs),
        "tool_name": "replace",
        "tool_input": {
            "file_path": str(inputs / "aws" / "authz.json"),
            "old_string": NO_PASS_ROLE,
            "new_string": PASS_ROLE,
        },
    }
    code, out, _ = _run("gemini", inputs, event, monkeypatch, capsys)
    assert code == 0 and out["decision"] == "deny" and "F-5b7793" in out["reason"]


def test_gemini_safe_write_gets_no_decision(inputs, monkeypatch, capsys):
    event = {
        "hook_event_name": "BeforeTool",
        "cwd": str(inputs),
        "tool_name": "write_file",
        "tool_input": {"file_path": "NOTES.md", "content": "hello\n"},
    }
    code, out, _ = _run("gemini", inputs, event, monkeypatch, capsys)
    assert code == 0 and out is None


def test_unknown_event_shape_is_no_decision_with_a_message(inputs, monkeypatch, capsys):
    code, out, err = _run("gemini", inputs, {"something": "else"}, monkeypatch, capsys)
    assert code == 0 and out is None and "no decision" in err


@pytest.mark.parametrize("agent", ["cursor", "copilot"])
def test_products_without_documented_edit_arguments_are_refused(agent, inputs, capsys):
    assert main(["gate", str(inputs), "--agent", agent]) == 2
    assert "not supported yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("agent", "event", "matcher"),
    [("codex", "PreToolUse", "^apply_patch$"), ("gemini", "BeforeTool", "write_file|replace")],
)
def test_print_config_for_each_product(agent, event, matcher, inputs, capsys):
    assert main(["gate", str(inputs), "--agent", agent, "--print-config"]) == 0
    out = capsys.readouterr()
    [hook] = json.loads(out.out)["hooks"][event]
    assert hook["matcher"] == matcher
    assert hook["hooks"][0]["command"].endswith(f"--agent {agent}")
