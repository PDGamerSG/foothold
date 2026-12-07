"""Measure the effect of withholding input layers on the fictional Acme fixture."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from foothold.paths import Finding
from foothold.scan import run_scan

ACME = Path(__file__).resolve().parents[1] / "fixtures" / "acme"
VARIANTS = (
    ("All inputs", ()),
    ("Without declared identities", ("identities.yml",)),
    ("Without workflow inputs", ("repos",)),
    ("Without IAM authorization and inventory", ("aws",)),
    ("Without AI agent configuration", ("<agent configs>",)),
)
AGENT_FILES = {".mcp.json", ".cursor", ".gemini", ".kiro", ".amazonq", ".vscode"}


def _ignore(omitted: tuple[str, ...]):
    def ignore(path: str, names: list[str]) -> set[str]:
        if "<agent configs>" in omitted:
            return {n for n in names if n in AGENT_FILES or (Path(path) == ACME and n == "agents")}
        return set(omitted) if Path(path) == ACME else set()

    return ignore


def evaluate() -> dict[str, list[Finding]]:
    findings = {}
    with tempfile.TemporaryDirectory(prefix="foothold-acme-layers-") as tmp:
        root = Path(tmp)
        for i, (label, omitted) in enumerate(VARIANTS):
            inputs = root / f"input-{i}"
            shutil.copytree(ACME, inputs, ignore=_ignore(omitted))
            findings[label] = run_scan(inputs, root / f"scan-{i}.rl").findings
    return findings


def main() -> None:
    results = evaluate()
    original = {f.id for f in results["All inputs"]}
    print("| Acme scan | Reachable | Unknown | Full-input findings retained |")
    print("|---|---:|---:|---:|")
    for label, findings in results.items():
        reachable = sum(f.verdict == "reachable" for f in findings)
        unknown = sum(f.verdict == "unknown" for f in findings)
        retained = len(original.intersection(f.id for f in findings))
        print(f"| {label} | {reachable} | {unknown} | {retained} of {len(original)} |")


if __name__ == "__main__":
    main()
