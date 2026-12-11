# Third-party notices

Foothold is licensed under the Apache License 2.0 ([LICENSE](LICENSE)). [NOTICE](NOTICE) carries the notices for the technique metadata and the evaluation data. This file lists the third-party material the web app bundles and the main libraries Foothold depends on.

## Bundled in the web app

| Material | Source | License |
| --- | --- | --- |
| Mona Sans (variable) | GitHub, through `@fontsource-variable/mona-sans` | SIL Open Font License 1.1 |
| Monaspace Neon | GitHub Next, through `@fontsource/monaspace-neon` | SIL Open Font License 1.1 |
| Lucide icons | `lucide-react` | ISC |
| React, three.js, React Three Fiber, Base UI, Motion, Shiki, Zustand, Tailwind CSS | npm packages listed in `web/package.json` | MIT |
| Wouter | `wouter` | Unlicense |

The full dependency tree and versions are in `web/package-lock.json`.

## Python dependencies

| Package | License |
| --- | --- |
| `relate-db` 1.5.0 | Apache-2.0 |
| PyYAML, Rich | MIT |
| `mcp` (optional) | MIT |
| Starlette, Uvicorn (optional) | BSD-3-Clause |
| `anthropic` (optional) | Apache-2.0 |
| `neo4j` (optional) | Apache-2.0 |

The full dependency tree and versions are in `uv.lock`.

## Data

| Material | Source | License |
| --- | --- | --- |
| AWS privilege-escalation technique metadata in `src/foothold/data` | [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud), Datadog | Apache-2.0 (see [NOTICE](NOTICE)) |
| Evaluation data in `eval/iam-vulnerable` | [IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable), Bishop Fox | MIT (see [NOTICE](NOTICE)) |
