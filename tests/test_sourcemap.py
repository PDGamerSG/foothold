from foothold.sourcemap import load_text, pointer


def test_lines_and_on_key():
    text = "name: ci\non:\n  push:\n    branches: [main]\njobs:\n  a:\n    x: 1\n"
    doc = load_text(text, "w.yml")
    assert "on" in doc.data and True not in doc.data
    assert doc.line("/on/push/branches/0") == 4
    assert doc.line("/jobs/a/x") == 7
    assert doc.line("/jobs/a/missing") == 6


def test_json_is_supported_and_quoted_scalars_stay_strings():
    doc = load_text('{\n  "a": [\n    {"b": "yes"}, {"c": 3}\n  ]\n}\n', "x.json")
    assert doc.data == {"a": [{"b": "yes"}, {"c": 3}]}
    assert doc.line("/a/1/c") == 3


def test_pointer_escapes():
    assert pointer("a/b", "c~d", 0) == "/a~1b/c~0d/0"
