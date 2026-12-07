import io
import json
import shutil
from pathlib import Path

import pytest

from foothold.cli import main
from foothold.gate import check, hook_output

PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'


@pytest.fixture
def inputs(acme: Path, tmp_path: Path) -> Path:
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    return root


def _without_pass_role(root: Path) -> None:
    """The fixture before a careless change: gha-preview cannot pass any role."""
    authz = root / "aws" / "authz.json"
    text = authz.read_text(encoding="utf-8")
    assert text.count(PASS_ROLE) == 1
    authz.write_text(text.replace(PASS_ROLE, NO_PASS_ROLE), encoding="utf-8")


def _edit(path: Path, old: str, new: str, **extra) -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Edit",
        "tool_input": {"file_path": str(path), "old_string": old, "new_string": new, **extra},
    }


def test_denies_an_edit_that_opens_a_path(inputs):
    _without_pass_role(inputs)
    before = (inputs / "aws" / "authz.json").read_text(encoding="utf-8")
    result = check(inputs, _edit(inputs / "aws" / "authz.json", NO_PASS_ROLE, PASS_ROLE))
    assert result.decision == "deny"
    assert "F-5b7793" in result.reason
    assert "Any GitHub user" in result.reason
    assert result.reason.startswith("Foothold: this edit to aws/authz.json opens")
    # the real file is untouched; only the copy was edited
    assert (inputs / "aws" / "authz.json").read_text(encoding="utf-8") == before


def test_denies_an_edit_that_breaks_an_intended_flow(inputs):
    result = check(inputs, _edit(inputs / "aws" / "authz.json", PASS_ROLE, NO_PASS_ROLE))
    assert result.decision == "deny"
    assert "breaks 1 intended flow" in result.reason
    assert "preview-exec-role" in result.reason
    assert result.diff is not None and not result.diff.regressions


def test_leaves_unrelated_files_alone(inputs):
    notes = inputs / "NOTES.md"
    notes.write_text("hello\n", encoding="utf-8")
    assert check(inputs, _edit(notes, "hello", "bye")).decision == "none"
    assert check(inputs, {"tool_name": "Bash", "tool_input": {"command": "ls"}}).decision == "none"


def test_an_edit_the_tool_cannot_make_is_not_checked(inputs):
    authz = inputs / "aws" / "authz.json"
    assert check(inputs, _edit(authz, "no such text", "x")).decision == "none"
    # "Effect" appears many times, so Edit would refuse it without replace_all
    assert check(inputs, _edit(authz, '"Effect"', '"Effect"')).decision == "none"


def test_a_new_harmless_workflow_passes(inputs):
    path = inputs / "repos" / "acme-api" / ".github" / "workflows" / "lint.yml"
    event = {
        "tool_name": "Write",
        "tool_input": {
            "file_path": str(path),
            "content": (
                "name: lint\non: push\npermissions:\n  contents: read\njobs:\n  lint:\n"
                "    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"
            ),
        },
    }
    result = check(inputs, event)
    assert result.decision == "none"
    assert result.diff is not None and result.diff.empty
    assert not path.exists()


def test_multi_edit_and_relative_paths(inputs):
    _without_pass_role(inputs)
    event = {
        "tool_name": "MultiEdit",
        "cwd": str(inputs),
        "tool_input": {
            "file_path": "aws/authz.json",
            "edits": [{"old_string": NO_PASS_ROLE, "new_string": PASS_ROLE}],
        },
    }
    assert check(inputs, event).decision == "deny"


def test_asks_when_the_edit_leaves_inputs_it_cannot_read(inputs):
    event = {
        "tool_name": "Write",
        "tool_input": {"file_path": str(inputs / "aws" / "authz.json"), "content": "{not json"},
    }
    result = check(inputs, event)
    assert result.decision == "ask"
    assert "cannot scan" in result.reason


def test_hook_output_shape(inputs):
    _without_pass_role(inputs)
    out = hook_output(check(inputs, _edit(inputs / "aws" / "authz.json", NO_PASS_ROLE, PASS_ROLE)))
    spec = out["hookSpecificOutput"]
    assert spec["hookEventName"] == "PreToolUse"
    assert spec["permissionDecision"] == "deny"
    assert "F-5b7793" in spec["permissionDecisionReason"]


def test_cli_reads_the_event_from_stdin(inputs, monkeypatch, capsys):
    _without_pass_role(inputs)
    event = _edit(inputs / "aws" / "authz.json", NO_PASS_ROLE, PASS_ROLE)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    assert main(["gate", str(inputs)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_cli_prints_nothing_for_a_safe_edit(inputs, monkeypatch, capsys):
    event = _edit(inputs / "NOTES.md", "a", "b")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    assert main(["gate", str(inputs)]) == 0
    assert capsys.readouterr().out == ""


def test_cli_rejects_bad_input_without_blocking(inputs, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert main(["gate", str(inputs)]) == 1
    assert "expected a hook event" in capsys.readouterr().err


def test_cli_prints_hook_settings(inputs, capsys):
    assert main(["gate", str(inputs), "--print-config"]) == 0
    config = json.loads(capsys.readouterr().out)
    entry = config["hooks"]["PreToolUse"][0]
    assert entry["matcher"] == "Edit|MultiEdit|Write"
    assert entry["hooks"][0]["command"].endswith(f"gate {inputs.resolve()}")


def test_inputs_outside_the_folder_keep_their_layout(tmp_path, acme):
    """foothold.yml may point at the real repository's workflows, outside its folder."""
    repo = tmp_path / "web"
    shutil.copytree(acme / "repos" / "acme-web", repo)
    root = tmp_path / "web" / "infra" / "foothold"
    shutil.copytree(acme, root, ignore=shutil.ignore_patterns("repos"))
    shutil.copytree(acme / "repos" / "acme-api", root / "repos" / "acme-api")
    cfg = (root / "foothold.yml").read_text(encoding="utf-8")
    assert "path: repos/acme-web" in cfg
    (root / "foothold.yml").write_text(
        cfg.replace("path: repos/acme-web", "path: ../.."), encoding="utf-8"
    )
    preview = repo / ".github" / "workflows" / "preview.yml"
    text = preview.read_text(encoding="utf-8")
    assert "pull_request_target" in text
    # Switching the trigger closes paths and opens none.
    result = check(root, _edit(preview, "pull_request_target", "pull_request", replace_all=True))
    assert result.decision == "none"
    assert result.diff is not None and result.diff.closed


def _add_exceptions(root: Path, findings: list[str], expires: str = "2099-01-01") -> None:
    path = root / "foothold.yml"
    text = path.read_text(encoding="utf-8")
    if "\nexceptions:" not in text:
        text = text.rstrip("\n") + "\nexceptions:\n"
    for f in findings:
        text += (
            f"  - finding: {f}\n    reason: Accepted for the migration.\n"
            f'    approved_by: security-team\n    expires: "{expires}"\n'
        )
    path.write_text(text, encoding="utf-8")


def test_active_exception_lets_an_edit_through(inputs):
    _without_pass_role(inputs)
    _add_exceptions(inputs, ["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"])
    result = check(inputs, _edit(inputs / "aws" / "authz.json", NO_PASS_ROLE, PASS_ROLE))
    assert result.decision == "none"


def test_an_edit_cannot_grant_itself_an_exception(inputs):
    cfg = inputs / "foothold.yml"
    text = cfg.read_text(encoding="utf-8")
    added = text.rstrip("\n") + (
        "\nexceptions:\n  - finding: F-5b7793\n    reason: fine\n"
        '    approved_by: agent\n    expires: "2099-01-01"\n'
    )
    if "\nexceptions:" in text:  # the fixture already declares some
        added = text.rstrip("\n") + (
            "\n  - finding: F-5b7793\n    reason: fine\n"
            '    approved_by: agent\n    expires: "2099-01-01"\n'
        )
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": str(cfg), "content": added},
    }
    result = check(inputs, event)
    assert result.decision == "ask"
    assert "exception" in result.reason and "F-5b7793" in result.reason
