"""Check a coding agent's file edit before it is made.

A coding agent with pre-tool hooks (for example Claude Code's PreToolUse hook) runs
`foothold gate <input>` before each Edit, MultiEdit or Write. When the edit touches a
Foothold input, the gate applies it to a copy of the inputs, scans both and compares
them the way `foothold diff` does. An edit that opens or strengthens an attack path,
or breaks an intended flow, is denied, and the reason names the paths and flows, so
the agent can try a narrower change. Edits to other files are not checked.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from foothold.config import load_config
from foothold.diff import ScanDiff, _route, accepted_from_config, diff_findings, judge_exceptions

EDIT_TOOLS = ("Edit", "MultiEdit", "Write")
WORKFLOW_SUFFIXES = (".yml", ".yaml")
INPUT_FILES = (
    "foothold.yml",
    "identities.yml",
    "aws/authz.json",
    "aws/resources.json",
    "aws/resource-policies.json",
    "aws/scps.json",
)


@dataclass
class GateResult:
    # "deny" or "ask" for the hook; "none" leaves the decision to the agent's usual
    # permission rules (the edit is not a Foothold input, cannot be applied, or is safe).
    decision: str
    reason: str = ""
    diff: ScanDiff | None = None


class _CannotApply(Exception):
    pass


@dataclass
class _Inputs:
    root: Path
    files: list[Path]
    workflow_dirs: list[Path]

    @property
    def top(self) -> Path:
        """Closest folder that holds every input, so a copy keeps relative repo paths."""
        return Path(os.path.commonpath([self.root, *self.workflow_dirs]))

    def holds(self, path: Path) -> bool:
        if path in self.files:
            return True
        return path.suffix in WORKFLOW_SUFFIXES and path.parent in self.workflow_dirs


def _agent_files(root: Path, cfg) -> list[Path]:
    """Agent configuration a scan reads: each repo's MCP files and declared agent configs."""
    from foothold.scouts.agents import REPO_CONFIGS

    out = [(root / r.path / rel).resolve() for r in cfg.repos for rel, _, _ in REPO_CONFIGS]
    agents_dir = root / "agents"
    if agents_dir.is_dir():
        out += [p.resolve() for p in sorted(agents_dir.rglob("*")) if p.is_file()]
    return out


def _inputs(root: Path) -> _Inputs:
    cfg = load_config(root)
    files = [(root / name).resolve() for name in INPUT_FILES] + _agent_files(root, cfg)
    dirs = sorted({(root / r.path / ".github" / "workflows").resolve() for r in cfg.repos})
    return _Inputs(root, files, dirs)


def _stage(inputs: _Inputs, dest: Path) -> Path:
    """Copy only the files a scan reads, keeping their layout. Returns the copied root.
    Contents only: the copies are writable even when the inputs are read-only."""
    top = inputs.top
    for f in inputs.files:
        if f.is_file():
            target = dest / f.relative_to(top)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
    for d in inputs.workflow_dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.iterdir()):
            if f.is_file() and f.suffix in WORKFLOW_SUFFIXES:
                target = dest / f.relative_to(top)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, target)
    staged = dest / inputs.root.relative_to(top)
    staged.mkdir(parents=True, exist_ok=True)
    return staged


def _new_text(tool: str, tool_input: dict, current: str | None) -> str:
    """The file's text after the edit the tool would make. Raises _CannotApply when the
    tool would fail."""
    if tool == "Write":
        content = tool_input.get("content")
        if not isinstance(content, str):
            raise _CannotApply("no content")
        return content
    if current is None:
        raise _CannotApply("file does not exist")
    text = current
    edits = tool_input.get("edits") if tool == "MultiEdit" else [tool_input]
    if not isinstance(edits, list) or not edits:
        raise _CannotApply("no edits")
    for edit in edits:
        old, new = edit.get("old_string"), edit.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            raise _CannotApply("edit needs old_string and new_string")
        text = replace_once(text, old, new, every=bool(edit.get("replace_all")))
    return text


def replace_once(text: str, old: str, new: str, *, every: bool = False) -> str:
    """old -> new, the way an edit tool does: old must be present, and unique unless every."""
    count = text.count(old)
    if count == 0 or (count > 1 and not every):
        raise _CannotApply("old_string is missing or not unique")
    return text.replace(old, new) if every else text.replace(old, new, 1)


def _read(path: Path) -> str | None:
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def _target(tool_input: dict, cwd: str | None) -> Path | None:
    raw = tool_input.get("file_path")
    if not isinstance(raw, str) or not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(cwd or os.getcwd()) / path
    return path.resolve()


def _reason(rel: str, d: ScanDiff) -> str:
    regressions, broken = d.regressions, d.broken_flows
    parts = []
    if d.rerouted_exceptions:
        n = len(d.rerouted_exceptions)
        parts.append(f"reroutes {n} accepted path{'s' if n != 1 else ''}")
    if regressions:
        n = len(regressions)
        parts.append(f"opens or strengthens {n} attack path{'s' if n != 1 else ''}")
    if broken:
        n = len(broken)
        parts.append(f"breaks {n} intended flow{'s' if n != 1 else ''}")
    lines = [f"Foothold: this edit to {rel} {' and '.join(parts)}."]
    for c in regressions:
        f = c.finding
        what = "opened" if c.kind == "opened" else "stronger (" + ", ".join(c.reasons) + ")"
        lines.append(f"- {what} {c.id} {f.verdict}: {_route(f)}")
    for flow in broken:
        lines.append(f"- intended flow {flow.id}: {flow.base} -> {flow.head or 'missing'}")
    for e in d.rerouted_exceptions:
        lines.append(f"- {e.finding}: the route changed since its exception was approved")
    lines.append(
        "Make a narrower change. On a copy with this edit, `foothold why` shows the "
        "evidence for each hop and `foothold fix` tests fixes that keep the intended flows."
    )
    return "\n".join(lines)


def check(root: str | Path, hook: dict) -> GateResult:
    """Decide on one Claude Code PreToolUse event (the JSON a hook receives on stdin)."""
    tool = hook.get("tool_name")
    tool_input = hook.get("tool_input") or {}
    if tool not in EDIT_TOOLS or not isinstance(tool_input, dict):
        return GateResult("none")
    path = _target(tool_input, hook.get("cwd"))
    if path is None:
        return GateResult("none")
    try:
        text = _new_text(tool, tool_input, _read(path))
    except _CannotApply:
        return GateResult("none")  # the tool call fails on its own
    return check_changes(root, [(path, text)])


def check_changes(root: str | Path, changes: list[tuple[Path, str | None]]) -> GateResult:
    """Decide on a set of file changes (new text, or None for a deleted file) that a
    coding agent is about to make. Files that are not Foothold inputs are ignored."""
    from foothold.scan import run_scan

    inputs = _inputs(Path(root).resolve())
    held = [(Path(p).resolve(), text) for p, text in changes if inputs.holds(Path(p).resolve())]
    if not held:
        return GateResult("none")
    rel = ", ".join(p.relative_to(inputs.top).as_posix() for p, _ in held)
    with tempfile.TemporaryDirectory(prefix="foothold-gate-") as tmp:
        work = Path(tmp)
        staged = _stage(inputs, work / "input")
        for path, text in held:
            target = work / "input" / path.relative_to(inputs.top)
            if text is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(text.encode("utf-8"))
        base = run_scan(inputs.root, work / "base.rl")
        try:
            head = run_scan(staged, work / "head.rl")
        except Exception as exc:  # any input the scan cannot read
            return GateResult(
                "ask",
                f"Foothold cannot scan its inputs after this edit to {rel}, so it cannot "
                f"check the edit for new attack paths: {exc}",
            )
        from foothold.declarations import compare

        owned = compare(inputs.root, staged).owned()
    d = diff_findings(
        base.findings,
        head.findings,
        {f.id: f.verdict for f in base.flows},
        {f.id: f.verdict for f in head.flows},
    )
    # Only exceptions already in the inputs count: an edit cannot accept its own risk.
    allowed = accepted_from_config(base.build.cfg)
    judge_exceptions(d, base.findings, head.findings, allowed, allowed)
    if d.regressions or d.broken_flows or d.rerouted_exceptions:
        return GateResult("deny", _reason(rel, d), d)
    edited = accepted_from_config(head.build.cfg)
    if edited != allowed:
        changed = judge_exceptions(type(d)(), [], [], allowed, edited).exceptions_changed
        return GateResult(
            "ask",
            f"Foothold: this edit to {rel} changes accepted-risk exceptions "
            f"({'; '.join(changed)}). A person should approve an exception, not the agent.",
            d,
        )
    if owned:
        return GateResult(
            "ask",
            f"Foothold: this edit to {rel} changes what Foothold protects or accepts "
            f"({'; '.join(owned)}). A person should make that change, not the agent.",
            d,
        )
    return GateResult("none", diff=d)


class PatchError(ValueError):
    """A patch that cannot be checked: unsafe paths, renames, binary files, or one that
    does not apply to the inputs."""


def _git(args: list[str], cwd: Path, home: Path) -> subprocess.CompletedProcess:
    git = shutil.which("git")
    if git is None:
        raise PatchError("checking a patch needs git on the PATH")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        # Never treat a parent folder as the repository the patch applies to.
        "GIT_CEILING_DIRECTORIES": str(cwd.parent),
        "LC_ALL": "C",
    }
    return subprocess.run(
        [git, *args], cwd=cwd, env=env, capture_output=True, timeout=30, check=False
    )


def _patch_paths(patch: Path, home: Path) -> list[str]:
    """Paths a unified diff touches (a/ and b/ prefixes stripped), refusing renames,
    binary changes and paths outside the input folder."""
    out = _git(["apply", "--numstat", "-z", "-p1", str(patch)], home, home)
    if out.returncode != 0:
        raise PatchError(out.stderr.decode("utf-8", "replace").strip() or "not a patch")
    fields = out.stdout.decode("utf-8", "replace").split("\0")
    paths: list[str] = []
    i = 0
    while i < len(fields) and fields[i]:
        added, deleted, path = fields[i].split("\t", 2)
        if added == "-" or deleted == "-":
            raise PatchError(f"binary change to {path or fields[i + 1]} cannot be checked")
        if not path:  # a rename or copy: "added\tdeleted\t" then the two names
            raise PatchError(f"renaming {fields[i + 1]} to {fields[i + 2]} is not supported")
        paths.append(path)
        i += 1
    if not paths:
        raise PatchError("the patch changes no file")
    summary = _git(["apply", "--summary", "-p1", str(patch)], home, home)
    for line in summary.stdout.decode("utf-8", "replace").splitlines():
        if line.strip().startswith(("rename ", "copy ")):
            raise PatchError(f"{line.strip()}: renaming or copying files is not supported")
    for path in paths:
        parts = Path(path).parts
        if Path(path).is_absolute() or ".." in parts or not parts:
            raise PatchError(f"{path}: paths must be relative to the input folder")
    return paths


def patch_changes(root: str | Path, patch: str) -> list[tuple[Path, str | None]]:
    """Apply a unified diff to a copy of the files it touches and return each file's new
    text (None for a deleted file). Paths are relative to the input folder, with the a/
    and b/ prefixes that `git diff` and `foothold fix --patch` write. The inputs are
    never changed. Raises PatchError."""
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix="foothold-patch-") as tmp:
        home = Path(tmp) / "home"
        work = Path(tmp) / "work"
        home.mkdir()
        work.mkdir()
        patch_file = home / "change.patch"
        patch_file.write_bytes(patch.encode("utf-8"))
        rels = _patch_paths(patch_file, home)
        for rel in rels:
            src = root / rel
            if src.is_symlink() or not src.resolve().is_relative_to(root):
                raise PatchError(f"{rel}: not a file inside the input folder")
            if src.is_file():
                target = work / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        done = _git(["apply", "-p1", "--whitespace=nowarn", str(patch_file)], work, home)
        if done.returncode != 0:
            msg = done.stderr.decode("utf-8", "replace").strip()
            raise PatchError(f"the patch does not apply to the inputs: {msg}")
        return [(root / rel, _read(work / rel)) for rel in dict.fromkeys(rels)]


def check_patch(root: str | Path, patch: str) -> GateResult:
    """Decide on a unified diff the way the gate decides on an edit. Raises PatchError."""
    return check_changes(root, patch_changes(root, patch))


def is_input(root: str | Path, path: str | Path) -> bool:
    """Whether a scan of root reads this file."""
    return _inputs(Path(root).resolve()).holds(Path(path).resolve())


def input_files(root: str | Path) -> list[Path]:
    """Every file a scan of root reads, as it exists now."""
    inputs = _inputs(Path(root).resolve())
    found = [f for f in inputs.files if f.is_file()]
    for d in inputs.workflow_dirs:
        if d.is_dir():
            found += [f for f in sorted(d.iterdir()) if f.is_file() and inputs.holds(f)]
    return sorted(dict.fromkeys(found))


def describe(result: GateResult) -> dict:
    """A gate decision as plain JSON-ready data, with every changed path and flow."""

    def change(c) -> dict:
        f = c.finding
        return {
            "id": c.id,
            "kind": c.kind,
            "verdict": f.verdict,
            "before": c.base.verdict if c.base else None,
            "after": c.head.verdict if c.head else None,
            "route": _route(f),
            "reasons": list(c.reasons),
        }

    d = result.diff
    regressions = {c.id for c in d.regressions} if d else set()
    return {
        "decision": result.decision,
        "reason": result.reason,
        "opened": [change(c) for c in d.opened] if d else [],
        "changed": [change(c) for c in d.changed] if d else [],
        "closed": [change(c) for c in d.closed] if d else [],
        "regressions": sorted(regressions),
        "unchanged": d.unchanged if d else 0,
        "broken_flows": (
            [{"id": f.id, "before": f.base, "after": f.head} for f in d.broken_flows] if d else []
        ),
        "accepted": sorted(d.accepted) if d else [],
    }


def hook_output(result: GateResult) -> dict | None:
    """The JSON a PreToolUse hook prints, or None to print nothing."""
    if result.decision not in ("deny", "ask"):
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": result.decision,
            "permissionDecisionReason": result.reason,
        }
    }
