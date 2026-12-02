"""Run the held-out IAM Vulnerable evaluation and print the results as Markdown.

    uv run python scripts/run_eval.py [eval/iam-vulnerable] [--out eval/iam-vulnerable/RESULTS.md]

Scans the converted input into a temporary Relate store, then scores it against
eval/iam-vulnerable/labels.yml.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from foothold.evaluate import load_labels, score, to_markdown
from foothold.scan import run_scan
from foothold.store import open_store


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", nargs="?", default="eval/iam-vulnerable")
    ap.add_argument("--out", help="also write the Markdown to this file")
    args = ap.parse_args()
    root = Path(args.input)
    labels = load_labels(root / "labels.yml")
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "eval.rl"
        result = run_scan(root, store)
        unsupported = [n for n in result.notes if n.startswith("technique ")]
        with open_store(store) as db:
            report = score(db, labels)
    text = to_markdown(report, unsupported)
    print(text, end="")
    if args.out:
        Path(args.out).write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
