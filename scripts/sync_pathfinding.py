"""Rebuild src/foothold/data/pathfinding_aws.json from a pathfinding.cloud checkout.

pathfinding.cloud (https://github.com/DataDog/pathfinding.cloud) is licensed under
Apache-2.0. Only the fields Foothold needs are kept.

Usage: uv run python scripts/sync_pathfinding.py <path-to-pathfinding.cloud>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

SOURCE = "https://github.com/DataDog/pathfinding.cloud/blob/main"
OUT = Path(__file__).resolve().parents[1] / "src" / "foothold" / "data" / "pathfinding_aws.json"


def first_paragraph(text: str | None) -> str:
    if not text:
        return ""
    return text.strip().split("\n\n", 1)[0].strip()


def main(root: str) -> int:
    paths = sorted(Path(root, "data", "paths", "aws").rglob("*.yaml"))
    entries = []
    for path in paths:
        doc = yaml.safe_load(path.read_text())
        entries.append(
            {
                "id": doc["id"],
                "name": doc["name"],
                "category": doc["category"],
                "services": doc.get("services", []),
                "required": [p["permission"] for p in doc["permissions"]["required"]],
                "summary": first_paragraph(doc.get("description")),
                "recommendation": first_paragraph(doc.get("recommendation")),
                "url": f"{SOURCE}/{path.relative_to(root).as_posix()}",
            }
        )
    OUT.write_text(json.dumps({"source": "pathfinding.cloud", "paths": entries}, indent=1) + "\n")
    print(f"wrote {len(entries)} paths to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
