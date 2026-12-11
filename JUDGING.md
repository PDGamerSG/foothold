# Judge guide

Each judging area of the Relate by Neo4j Hackathon 2026, the command or file that shows it, and what you should see. Commands run from the repository root on a clean checkout after `uv sync --all-extras`, as CI does. A plain `uv sync` works for every command here, but `pytest` then skips the 55 tests that need the optional `api` and `mcp` extras. No API key, account or token is needed: everything runs on the fictional Acme company in `fixtures/acme`.

## Fastest path

| Time | What to do | What you should see |
| --- | --- | --- |
| 1 minute | Open [foothold.pallabdas.me](https://foothold.pallabdas.me/) | The landing page with 13 attack paths (23 routes in all) to production data, 12 of 13 closed by 5 tested patches, 0 intended flows broken |
| 2 minutes | Play [the demo](https://foothold.pallabdas.me/demo) | A captioned walkthrough built from the committed scan: the problem, the graph, one route with its evidence, tested fixes, the plan, a failing pull request check, a coding agent's edit denied, and where Foothold runs |
| 3 minutes | Take [the tour](https://foothold.pallabdas.me/tour) | Six stops, each linking to the full page: three run a live Cypher query on the hosted Relate store, one runs a live pull-request check on the hosted API, and two show the committed example data |
| 1 minute | `uv run foothold why stores/acme.rl F-5b7793` | One route from any GitHub user to the customer data in 4 hops, with the file and line behind each hop |
| About 10 minutes | `scripts/verify.sh` | Every CI check on your machine, ending with `All checks passed.` |

`scripts/verify.sh` needs uv, Node 24 with npm, git and Docker. `SKIP_DOCKER=1 scripts/verify.sh` skips the image check.

## Scoring areas

| Area | Evidence | Command or file | Expected result |
| --- | --- | --- | --- |
| Relate and connected context | Identities, workflows, IAM and AI agents in one embedded Relate graph. Routes, fixes, plans and evidence are relationships too, so each question is one traversal | [README: How it uses Relate](README.md#how-it-uses-relate), `src/foothold/paths.py`, `src/foothold/schema.py` | `uv run foothold query stores/acme.rl --list` lists the named queries; `uv run foothold choke stores/acme.rl` puts `build` and `gha-preview` first, with 12 of the 23 routes through them |
| Relate runs as described | Single-file mode: embedded `relate-db` 1.5.0 writes one `.rl` file per scan; the same file is served read-only for the dashboard and MCP | `stores/acme.rl`, `deploy/query` | `uv run foothold query stores/acme.rl "MATCH (n) RETURN count(n) AS nodes"` returns 217 |
| Relate transactions | Each tested fix's cut is deleted inside a Relate transaction on a copy of the store, the routes are recounted, then rolled back | `src/foothold/rehearse.py` | `uv run foothold rehearse stores/acme.rl` ends with "Graph cut and rescan agree on 10 of 24" and leaves `stores/acme.rl` unchanged |
| Functionality and completeness | Scan, explain, test fixes, plan, compare a pull request, gate a coding agent's edit, check guardrail policies written as Cypher, export the graph for BloodHound, Gephi or Neo4j, serve over MCP and HTTP | [Command-line guide](docs/cli.md) | `uv run foothold fix fixtures/acme --plan` prints "5 patches close 12 of 13 paths; 0 intended flows broken; verified as one change once 1 patch gets its manual input (see 'before applying')"; the input is the pinned commit of a third-party action |
| Pull request check | The composite Action compares base and head and fails when a route opens | [`action.yml`](action.yml), [Pull request check](docs/pull-request-check.md) | `uv run scripts/demo_diff.sh` reports `**4 opened**, **0 closed**, 2 changed, 7 unchanged.` and exits 1 |
| Usefulness | Platform and security engineers reviewing workflow or IAM changes get each new route, its evidence and a tested fix before merge | [README](README.md), [the briefing page](https://foothold.pallabdas.me/briefing) | The README's first screen states the question and who it is for |
| Results | IAM Vulnerable, held out from development; an independent oracle; incident replays | [eval/README.md](eval/README.md) | `uv run python scripts/run_eval.py --out /tmp/RESULTS.md`: 27 of 28 default-deployment escalations found, 0 false alarms of 5 |
| Flat scanner | zizmor on the 46 census repositories, each finding placed against Foothold's routes | [eval/README.md](eval/README.md#a-flat-scanner-against-the-graph) | `GITHUB_TOKEN=... uv run python scripts/compare_flat_scanner.py`: 1,381 zizmor findings, 263 on a route |
| Results reproduce | The oracle and the web app's data are regenerated from the committed store | `uv run python scripts/run_oracle.py`, `uv run python scripts/export_site_data.py && git diff --exit-code web/public/data/` | "13 pairs, 23 oracle routes, 23 Foothold routes: identical"; no diff |
| Tests | The Python suite and the web app's unit tests | `uv run pytest -q`; `cd web && npm test` | 514 passed, 1 skipped; 231 web tests in 28 files pass |
| Deployment | The query service image, run with the example environment | [`deploy/query/Dockerfile`](deploy/query/Dockerfile), [`.env.example`](.env.example), [`render.yaml`](render.yaml) | `scripts/check_query_image.sh IMAGE` counts 13 findings through the HTTP Query API and gets `F-5b7793` from `foothold api` |
| CI | Every push to `main` and every pull request | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Jobs `test` (ruff, pytest), `web` (typecheck, tests, build), `reproduce` (oracle, site data) and `docker` (image build and query check) |
| Security | Read-only stores, bounded queries, rate-limited repository scans, no network use in `scan`, `diff`, `fix` or `gate`. A pull request cannot accept its own risk or drop a crown jewel, identity, trusted account or policy in the same change as configuration | [Threat model](docs/security/threat-model.md) | Writes to the hosted store fail; each statement is limited to 10 seconds and 12 hops |
| Documentation and reproducibility | README, docs index, configuration and troubleshooting | [README](README.md), [`docs/README.md`](docs/README.md) | Quick start runs with no key; every relative link resolves |
| Creativity | Joins developer identities, CI, cloud IAM and AI agents in one graph, and proves fixes by rescanning edited copies, not by deleting edges | [Design](docs/design.md) | |
| License | Apache-2.0 | [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | |

## Known limits

The [README](README.md#known-limits) lists them. In short: one AWS account per scan, from exported files only, and testing fixes on a large account is slow because every candidate is a full rescan.
