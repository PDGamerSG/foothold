"""Concrete edits to input files.

A fix is a list of edits. Each edit checks that the file still holds what it expects
before it changes anything, so a stale edit fails loudly instead of corrupting a file.
Edits run in list order, and each one sees the file as the previous edits left it.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class EditError(ValueError):
    pass


@dataclass(frozen=True)
class LineEdit:
    """Replace lines start .. start+len(old)-1 (1-based) of a text file."""

    file: str
    start: int
    old: tuple[str, ...]
    new: tuple[str, ...]

    def apply(self, root: Path) -> None:
        path = root / self.file
        lines = path.read_text().split("\n")
        i = self.start - 1
        current = tuple(lines[i : i + len(self.old)])
        if current != self.old:
            raise EditError(f"{self.file}:{self.start}: expected {self.old!r}, found {current!r}")
        lines[i : i + len(self.old)] = list(self.new)
        path.write_text("\n".join(lines))


def _tokens(pointer: str) -> list[str]:
    if not pointer:
        return []
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer.lstrip("/").split("/")]


def _indent_of(text: str) -> int:
    for line in text.splitlines()[1:]:
        stripped = line.lstrip(" ")
        if stripped and len(stripped) != len(line):
            return len(line) - len(stripped)
    return 2


@dataclass(frozen=True)
class JsonEdit:
    """Set (or remove) the value at a JSON pointer in a JSON file.

    The file is written back with its own indentation, so a diff shows only the change.
    """

    file: str
    pointer: str
    value: Any = None
    remove: bool = False

    def apply(self, root: Path) -> None:
        path = root / self.file
        text = path.read_text()
        data = json.loads(text)
        tokens = _tokens(self.pointer)
        if not tokens:
            raise EditError("cannot replace a whole JSON document")
        parent = data
        for tok in tokens[:-1]:
            parent = parent[int(tok)] if isinstance(parent, list) else parent[tok]
        last = tokens[-1]
        try:
            if isinstance(parent, list):
                idx = int(last)
                if self.remove:
                    del parent[idx]
                elif idx == len(parent):
                    parent.append(self.value)
                else:
                    parent[idx] = self.value
            elif self.remove:
                del parent[last]
            else:
                parent[last] = self.value
        except (KeyError, IndexError) as exc:
            raise EditError(f"{self.file}{self.pointer}: {exc}") from exc
        out = json.dumps(data, indent=_indent_of(text))
        path.write_text(out + ("\n" if text.endswith("\n") else ""))


Edit = LineEdit | JsonEdit


def apply_edits(root: Path, edits: list[Edit]) -> dict[str, tuple[str, str]]:
    """Apply edits under root and return {file: (before, after)}."""
    before: dict[str, str] = {}
    for edit in edits:
        before.setdefault(edit.file, (root / edit.file).read_text())
        edit.apply(root)
    return {f: (text, (root / f).read_text()) for f, text in before.items()}


def _range(start: int, stop: int) -> str:
    """A hunk range in unified diff notation (as difflib writes it)."""
    length = stop - start
    first = start + 1 if length else start
    return str(first) if length == 1 else f"{first},{length}"


def _hunks(a: list[str], b: list[str], fromfile: str, tofile: str, n: int = 3) -> list[str]:
    """Unified diff lines. Unlike difflib.unified_diff, this turns off the "popular line"
    heuristic, which on JSON files over 200 lines treats lines such as `},` as noise and
    reports a small edit as a rewrite of most of the file."""
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out: list[str] = []
    for group in matcher.get_grouped_opcodes(n):
        if not out:
            out += [f"--- {fromfile}\n", f"+++ {tofile}\n"]
        first, last = group[0], group[-1]
        out.append(f"@@ -{_range(first[1], last[2])} +{_range(first[3], last[4])} @@\n")
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                out += [" " + line for line in a[i1:i2]]
                continue
            if tag in ("replace", "delete"):
                out += ["-" + line for line in a[i1:i2]]
            if tag in ("replace", "insert"):
                out += ["+" + line for line in b[j1:j2]]
    return out


def unified_diff(changes: dict[str, tuple[str, str]]) -> str:
    """A patch that `git apply` accepts from inside the input folder."""
    out: list[str] = []
    for file in sorted(changes):
        old, new = changes[file]
        out.extend(
            _hunks(
                old.splitlines(keepends=True),
                new.splitlines(keepends=True),
                f"a/{file}",
                f"b/{file}",
            )
        )
    return "".join(line if line.endswith("\n") else line + "\n" for line in out)


def changed_lines(diff: str) -> int:
    return sum(
        1 for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))
    )
