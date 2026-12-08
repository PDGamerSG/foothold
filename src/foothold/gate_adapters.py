"""`foothold gate --agent <product>`: the same edit check for other coding agents.

Each adapter turns one product's pre-tool hook event into the file changes the tool is
about to make, runs `gate.check_changes`, and writes the decision the way that product
reads it. Only products whose hook contract and edit-tool arguments are documented are
supported:

- claude: Claude Code `PreToolUse`; `Edit`, `MultiEdit`, `Write` (code.claude.com/docs/en/hooks).
- codex: OpenAI Codex `PreToolUse`; `apply_patch` with the patch in `tool_input.command`
  (learn.chatgpt.com/docs/hooks.md), in the grammar of codex-rs/core/assets/tools/
  apply_patch.lark. Codex does not support "ask"; an edit that needs a person is denied
  with that reason.
- gemini: Gemini CLI `BeforeTool`; `write_file` (`file_path`, `content`) and `replace`
  (`file_path`, `old_string`, `new_string`, `allow_multiple`), answered with
  `{"decision": "deny", "reason": ...}` (geminicli.com/docs/hooks/reference).

Cursor and GitHub Copilot document their hook events but not the arguments of their
file-edit tools, so they are not supported yet.
"""

from __future__ import annotations

import os
from pathlib import Path

from foothold.gate import (
    EDIT_TOOLS,
    GateResult,
    _CannotApply,
    _read,
    check,
    check_changes,
    hook_output,
    replace_once,
)

SUPPORTED = ("claude", "codex", "gemini")
NOT_YET = {
    "cursor": "Cursor's hook documentation does not give the preToolUse arguments of its "
    "Write tool",
    "copilot": "GitHub Copilot's hook documentation does not give the toolArgs of its edit and "
    "create tools",
}


class UnknownEvent(ValueError):
    """The event is not one this adapter understands; the gate makes no decision."""


def _resolve(path: str, cwd: str | None) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path(cwd or os.getcwd()) / p
    return p.resolve()


# ---- Codex apply_patch ---------------------------------------------------------


def _apply_chunks(text: str, chunks: list[tuple[str | None, list[str]]]) -> str:
    """Apply update chunks (context marker, change lines) to text, in order."""
    ends_nl = text.endswith("\n")
    lines = text.split("\n")
    if ends_nl:
        lines = lines[:-1]
    cursor = 0
    for marker, body in chunks:
        if marker:
            hit = next(
                (i for i in range(cursor, len(lines)) if lines[i].strip() == marker.strip()), None
            )
            if hit is None:
                raise _CannotApply(f"context {marker!r} not found")
            cursor = hit + 1
        old = [ln[1:] for ln in body if ln[:1] in (" ", "-")]
        new = [ln[1:] for ln in body if ln[:1] in (" ", "+")]
        if not old:
            lines[cursor:cursor] = new
            cursor += len(new)
            continue
        at = next(
            (i for i in range(cursor, len(lines) - len(old) + 1) if lines[i : i + len(old)] == old),
            None,
        )
        if at is None:  # Codex also matches ignoring trailing whitespace
            at = next(
                (
                    i
                    for i in range(cursor, len(lines) - len(old) + 1)
                    if [ln.rstrip() for ln in lines[i : i + len(old)]] == [o.rstrip() for o in old]
                ),
                None,
            )
        if at is None:
            raise _CannotApply("patch lines not found in the file")
        lines[at : at + len(old)] = new
        cursor = at + len(new)
    return "\n".join(lines) + ("\n" if ends_nl or not lines else "")


def codex_changes(patch: str, cwd: str | None) -> list[tuple[Path, str | None]]:
    """The files an apply_patch call writes, with their new text (None: deleted)."""
    rows = patch.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(rows) and not rows[i].strip():
        i += 1
    if i >= len(rows) or rows[i].strip() != "*** Begin Patch":
        raise _CannotApply("not an apply_patch patch")
    i += 1
    out: list[tuple[Path, str | None]] = []
    while i < len(rows):
        row = rows[i].strip()
        if row == "*** End Patch":
            return out
        if row.startswith("*** Environment ID:"):
            i += 1
        elif row.startswith("*** Add File: "):
            path = _resolve(row[len("*** Add File: ") :], cwd)
            i += 1
            added = []
            while i < len(rows) and rows[i].startswith("+"):
                added.append(rows[i][1:])
                i += 1
            out.append((path, "\n".join(added) + "\n"))
        elif row.startswith("*** Delete File: "):
            out.append((_resolve(row[len("*** Delete File: ") :], cwd), None))
            i += 1
        elif row.startswith("*** Update File: "):
            path = _resolve(row[len("*** Update File: ") :], cwd)
            i += 1
            target = path
            if i < len(rows) and rows[i].strip().startswith("*** Move to: "):
                target = _resolve(rows[i].strip()[len("*** Move to: ") :], cwd)
                i += 1
            chunks: list[tuple[str | None, list[str]]] = []
            marker: str | None = None
            body: list[str] = []
            while i < len(rows):
                row_i = rows[i]
                if row_i.strip() == "*** End of File":
                    i += 1
                    continue
                if row_i.strip().startswith("*** "):
                    break
                if row_i.startswith("@@"):
                    if body or marker is not None:
                        chunks.append((marker, body))
                    marker = row_i[2:].strip() or None
                    body = []
                elif row_i[:1] in (" ", "-", "+"):
                    body.append(row_i)
                elif row_i == "":
                    body.append(" ")  # an empty context line
                else:
                    raise _CannotApply(f"unexpected patch line {row_i!r}")
                i += 1
            if body or marker is not None:
                chunks.append((marker, body))
            current = _read(path)
            if current is None:
                raise _CannotApply(f"{path} does not exist")
            new_text = _apply_chunks(current, chunks)
            if target != path:
                out.append((path, None))
            out.append((target, new_text))
        elif not row:
            i += 1
        else:
            raise _CannotApply(f"unexpected patch line {rows[i]!r}")
    raise _CannotApply("patch has no *** End Patch")


# ---- per product ---------------------------------------------------------------


def decide(agent: str, root: Path, event: dict) -> GateResult:
    if agent == "claude":
        if "tool_name" not in event:
            raise UnknownEvent("no tool_name in the event")
        return check(root, event)
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        raise UnknownEvent("no tool_name and tool_input in the event")
    cwd = event.get("cwd")
    try:
        if agent == "codex":
            if tool != "apply_patch":
                return GateResult("none")
            patch = tool_input.get("command")
            if not isinstance(patch, str):
                raise UnknownEvent("apply_patch without a command string")
            changes = codex_changes(patch, cwd)
        elif agent == "gemini":
            if tool not in ("write_file", "replace") or "file_path" not in tool_input:
                return GateResult("none")
            path = _resolve(str(tool_input["file_path"]), cwd)
            if tool == "write_file":
                content = tool_input.get("content")
                if not isinstance(content, str):
                    return GateResult("none")
                changes = [(path, content)]
            else:
                current = _read(path)
                old, new = tool_input.get("old_string"), tool_input.get("new_string")
                if current is None or not isinstance(old, str) or not isinstance(new, str):
                    return GateResult("none")
                every = bool(tool_input.get("allow_multiple"))
                changes = [(path, replace_once(current, old, new, every=every))]
        else:
            raise UnknownEvent(f"no adapter for {agent}")
    except _CannotApply:
        return GateResult("none")  # the tool call fails on its own
    return check_changes(root, changes)


def output(agent: str, result: GateResult) -> dict | None:
    """What the hook prints on stdout, or None to print nothing."""
    if agent == "claude":
        return hook_output(result)
    if result.decision not in ("deny", "ask"):
        return None
    reason = result.reason
    if result.decision == "ask":
        reason = "A person should review this edit first. " + reason
    if agent == "codex":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    return {"decision": "deny", "reason": reason}


def config(agent: str, command: str) -> tuple[str, dict]:
    """(where it goes, the hook configuration) for one product."""
    if agent == "codex":
        return ".codex/hooks.json (trusted project) or ~/.codex/hooks.json", {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "^apply_patch$", "hooks": [{"type": "command", "command": command}]}
                ]
            }
        }
    if agent == "gemini":
        return ".gemini/settings.json", {
            "hooks": {
                "BeforeTool": [
                    {
                        "matcher": "write_file|replace",
                        "hooks": [{"type": "command", "command": command}],
                    }
                ]
            }
        }
    return ".claude/settings.json", {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "|".join(EDIT_TOOLS),
                    "hooks": [{"type": "command", "command": command, "timeout": 120}],
                }
            ]
        }
    }
