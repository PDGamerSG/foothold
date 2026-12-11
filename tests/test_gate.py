import io
import json
import shutil
from pathlib import Path

import pytest

from foothold.cli import main
from foothold.gate import PatchError, check, check_patch, hook_output, patch_changes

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
    # The edit opens four paths and adds routes to two of Priya's: all six need one.
    _add_exceptions(inputs, ["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"])
    result = check(inputs, _edit(inputs / "aws" / "authz.json", NO_PASS_ROLE, PASS_ROLE))
    assert result.decision == "deny" and "new route" in result.reason
    _add_exceptions(inputs, ["F-1a552d", "F-cd9f86"])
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


def test_an_edit_cannot_stop_foothold_watching_a_crown_jewel(inputs):
    cfg = inputs / "foothold.yml"
    text = cfg.read_text(encoding="utf-8")
    jewel = (
        "  - arn: arn:aws:secretsmanager:us-east-1:111122223333:secret:prod/db-password\n"
        "    reason: Production database password\n"
        '    actions: ["secretsmanager:GetSecretValue"]\n'
    )
    assert jewel in text
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": str(cfg), "content": text.replace(jewel, "")},
    }
    result = check(inputs, event)
    assert result.decision == "ask"
    assert "crown jewel" in result.reason and "prod/db-password removed" in result.reason


def test_an_edit_cannot_mark_an_outside_account_as_the_organizations_own(inputs):
    cfg = inputs / "foothold.yml"
    text = cfg.read_text(encoding="utf-8")
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {
            "file_path": str(cfg),
            "content": text + '\ntrusted_accounts: ["555566667777"]\n',
        },
    }
    result = check(inputs, event)
    assert result.decision == "ask"
    assert "AWS account 555566667777 marked as trusted" in result.reason


def _patch(rel: str, before: str | None, after: str | None) -> str:
    import difflib

    a = before.splitlines(keepends=True) if before is not None else []
    b = after.splitlines(keepends=True) if after is not None else []
    old = f"a/{rel}" if before is not None else "/dev/null"
    new = f"b/{rel}" if after is not None else "/dev/null"
    return "".join(difflib.unified_diff(a, b, old, new))


def test_patch_changes_returns_new_text_and_leaves_the_inputs_alone(inputs):
    authz = inputs / "aws" / "authz.json"
    text = authz.read_text(encoding="utf-8")
    changes = patch_changes(
        inputs, _patch("aws/authz.json", text, text.replace(PASS_ROLE, NO_PASS_ROLE))
    )
    assert changes == [(authz.resolve(), text.replace(PASS_ROLE, NO_PASS_ROLE))]
    assert authz.read_text(encoding="utf-8") == text


def test_patch_changes_handles_new_and_deleted_files(inputs):
    wf = "repos/acme-web/.github/workflows/new.yml"
    new = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
    ci = inputs / "repos/acme-web/.github/workflows/ci.yml"
    patch = _patch(wf, None, new) + _patch(
        "repos/acme-web/.github/workflows/ci.yml", ci.read_text(encoding="utf-8"), None
    )
    changes = dict(patch_changes(inputs, patch))
    assert changes[(inputs / wf).resolve()] == new
    assert changes[ci.resolve()] is None
    assert ci.exists() and not (inputs / wf).exists()


@pytest.mark.parametrize(
    "patch, message",
    [
        ("--- a/../secret\n+++ b/../secret\n@@ -1 +1 @@\n-a\n+b\n", "relative to the input"),
        ("hello\n", "No valid patches"),
        (
            "--- a/aws/authz.json\n+++ b/aws/authz.json\n@@ -1 +1 @@\n-not there\n+x\n",
            "does not apply",
        ),
        (
            "diff --git a/foothold.yml b/other.yml\nsimilarity index 100%\n"
            "rename from foothold.yml\nrename to other.yml\n",
            "renaming",
        ),
    ],
)
def test_patch_changes_refuses_patches_it_cannot_check(inputs, patch, message):
    with pytest.raises(PatchError, match=message):
        patch_changes(inputs, patch)


def test_check_patch_denies_a_patch_that_opens_a_path(inputs):
    _without_pass_role(inputs)
    authz = inputs / "aws" / "authz.json"
    text = authz.read_text(encoding="utf-8")
    result = check_patch(
        inputs, _patch("aws/authz.json", text, text.replace(NO_PASS_ROLE, PASS_ROLE))
    )
    assert result.decision == "deny" and "F-5b7793" in result.reason
    assert authz.read_text(encoding="utf-8") == text


def test_checks_work_when_the_inputs_are_read_only(inputs):
    """The hosted API keeps its copy of the fixture read-only."""
    import os
    import stat

    _without_pass_role(inputs)
    authz = inputs / "aws" / "authz.json"
    text = authz.read_text(encoding="utf-8")
    files = [p for p in inputs.rglob("*") if p.is_file()]
    for p in files:
        p.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    try:
        edit = check(inputs, _edit(authz, NO_PASS_ROLE, PASS_ROLE))
        assert edit.decision == "deny" and "F-5b7793" in edit.reason
        widen = _patch("aws/authz.json", text, text.replace(NO_PASS_ROLE, PASS_ROLE))
        assert check_patch(inputs, widen).decision == "deny"
    finally:
        for p in files:
            os.chmod(p, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
