import json

import pytest

from foothold.fixes.edits import (
    EditError,
    JsonEdit,
    LineEdit,
    apply_edits,
    changed_lines,
    unified_diff,
)


def test_line_edit_replaces_and_checks(tmp_path):
    (tmp_path / "w.yml").write_text("a: 1\nb: 2\nc: 3\n")
    changes = apply_edits(tmp_path, [LineEdit("w.yml", 2, ("b: 2",), ("b: 3", "d: 4"))])
    assert (tmp_path / "w.yml").read_text() == "a: 1\nb: 3\nd: 4\nc: 3\n"
    diff = unified_diff(changes)
    assert diff.startswith("--- a/w.yml\n+++ b/w.yml\n")
    assert changed_lines(diff) == 3
    with pytest.raises(EditError):
        LineEdit("w.yml", 2, ("b: 2",), ()).apply(tmp_path)


def test_json_edit_keeps_indent_and_supports_append_and_remove(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps({"S": [{"x": 1}, {"x": 2}]}, indent=4) + "\n")
    apply_edits(
        tmp_path,
        [
            JsonEdit("a.json", "/S/0/x", 5),
            JsonEdit("a.json", "/S/2", {"x": 3}),
            JsonEdit("a.json", "/S/1", remove=True),
        ],
    )
    text = path.read_text()
    assert json.loads(text) == {"S": [{"x": 5}, {"x": 3}]}
    assert text.endswith("\n") and '\n    "S"' in text
    with pytest.raises(EditError):
        JsonEdit("a.json", "/S/9", remove=True).apply(tmp_path)


def test_a_small_edit_to_a_long_json_file_stays_a_small_patch(tmp_path):
    import json

    from foothold.fixes.edits import JsonEdit, apply_edits, changed_lines, unified_diff

    doc = {"Items": [{"Name": f"item-{i}", "Tags": {"a": 1}, "List": [1, 2]} for i in range(60)]}
    (tmp_path / "big.json").write_text(json.dumps(doc, indent=2) + "\n")
    changes = apply_edits(tmp_path, [JsonEdit("big.json", "/Items/30/Name", "renamed")])
    assert changed_lines(unified_diff(changes)) == 2
