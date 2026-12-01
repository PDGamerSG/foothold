"""Load YAML or JSON while remembering the line of every value.

PyYAML's composer keeps a start mark on every node. Walking the composed tree gives
both the Python value and a map from a JSON-pointer-style path to its 1-based line,
which is what evidence records point at. JSON is a subset of YAML, so the same
loader handles IAM documents and workflow files.

Mapping keys are always kept as their source text, so a workflow's `on:` key stays
"on" instead of turning into the boolean True.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_BOOL_TRUE = {"y", "yes", "true", "on"}
_BOOL_FALSE = {"n", "no", "false", "off"}


@dataclass
class SourceDoc:
    path: str  # path relative to the scan root, used in evidence
    data: Any
    lines: dict[str, int]
    text: str

    def line(self, pointer: str) -> int | None:
        """Line of the value at pointer, or of its closest ancestor."""
        while True:
            if pointer in self.lines:
                return self.lines[pointer]
            if not pointer or "/" not in pointer:
                return None
            pointer = pointer.rsplit("/", 1)[0]


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def pointer(*tokens: Any) -> str:
    return "".join("/" + _escape(str(t)) for t in tokens)


def _scalar(node: yaml.ScalarNode) -> Any:
    tag, value = node.tag, node.value
    if node.style in ("'", '"'):
        return value
    if tag.endswith(":null"):
        return None
    if tag.endswith(":bool"):
        low = value.lower()
        if low in _BOOL_TRUE:
            return True
        if low in _BOOL_FALSE:
            return False
    if tag.endswith(":int"):
        try:
            return int(value.replace("_", ""), 0)
        except ValueError:
            return value
    if tag.endswith(":float"):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def _walk(node: yaml.Node, path: str, lines: dict[str, int]) -> Any:
    lines[path] = node.start_mark.line + 1
    if isinstance(node, yaml.MappingNode):
        out: dict[str, Any] = {}
        for key_node, value_node in node.value:
            key = str(key_node.value)
            child = f"{path}/{_escape(key)}"
            out[key] = _walk(value_node, child, lines)
            # Point at the line where the key is written, not where its value starts.
            lines[child] = key_node.start_mark.line + 1
        return out
    if isinstance(node, yaml.SequenceNode):
        return [_walk(child, f"{path}/{i}", lines) for i, child in enumerate(node.value)]
    return _scalar(node)


def load_text(text: str, rel_path: str) -> SourceDoc:
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    lines: dict[str, int] = {}
    data = None if root is None else _walk(root, "", lines)
    return SourceDoc(rel_path, data, lines, text)


def load(path: Path, root: Path) -> SourceDoc:
    text = path.read_text(encoding="utf-8")
    return load_text(text, path.relative_to(root).as_posix())
