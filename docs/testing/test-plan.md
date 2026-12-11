# Test plan

## What runs on every change

`.github/workflows/ci.yml` runs on every push to `main` and every pull request:

| Job | Commands | Checks |
| --- | --- | --- |
| `test` | `uv sync --all-extras`, `uv run ruff check .`, `uv run pytest -q` | Lint and the Python test suite in `tests/` |
| `web` | `npm ci`, `npm run typecheck`, `npm test`, `npm run build` in `web/` | TypeScript types, the Vitest tests in `web/src/**/*.test.ts`, and a production build |
| `reproduce` | `scripts/run_oracle.py`, `scripts/export_site_data.py` then `git diff --exit-code web/public/data/` | The independent oracle finds the same routes as the committed store, and the web app's data regenerates byte for byte |
| `docker` | `docker build -f deploy/query/Dockerfile`, `scripts/check_query_image.sh` | The query service image starts with `.env.example`, counts 13 findings through the HTTP Query API and answers `foothold api` |

`.github/workflows/foothold.yml` runs Foothold's own Action on the Acme fixture, so a change that breaks the Action fails there.

`scripts/verify.sh` runs the same checks on a local machine in one command, in the same order (`SKIP_DOCKER=1` skips the image). On 2026-12-11, after the merges up to #123, the Python suite reported 506 passed and 1 skipped, and the web app 231 tests in 28 files.

## What the Python tests cover

| Area | Test files |
| --- | --- |
| Input readers and rules | `test_github.py`, `test_actions_rules.py`, `test_aws_rules.py`, `test_policy.py`, `test_policy_versions.py`, `test_resource_policies.py`, `test_scps.py`, `test_inventory.py`, `test_agents.py`, `test_flows.py` |
| The graph and routes | `test_model.py`, `test_paths.py`, `test_connected.py`, `test_scan_store.py`, `test_queries.py`, `test_vocab.py`, `test_sourcemap.py` |
| The committed store | `test_committed_store.py` fails when `stores/acme.rl` no longer matches what the current code builds from `fixtures/acme` |
| Fixes and plans | `test_fixes.py`, `test_edits.py`, `test_plan.py`, `test_rehearse.py` |
| Pull request comparison | `test_diff.py` (including the README's `foothold diff` example), `test_review_attack.py`, `test_sarif.py`, `test_history.py` |
| Coding agents | `test_gate.py`, `test_gate_adapters.py`, `test_agent.py`, `test_mcp_tools.py` |
| Importers | `test_terraform.py`, `test_aws_cli.py` |
| Repository scans | `test_repo_scan.py`, `test_repo_api.py` |
| Serving | `test_api.py`, `test_view.py`, `test_explore.py`, `test_fleet.py`, `test_deploy.py` (the Relate pin in the Dockerfile matches `pyproject.toml`), `test_watchdog.py` |
| Site data | `test_export_site_data.py`, `test_export_scenarios.py`, `test_export_evaluation.py`, `test_scripts.py` |
| Evaluation | `test_eval.py`, `test_oracle.py` (the Relate path query against an independent depth-first search), `test_incidents.py` (each incident replay is found and has a tested fix) |

## Evaluation

The evaluation is separate from the test suite because parts of it take minutes to hours. Method, results and how to rerun each part are in [eval/README.md](../../eval/README.md):

- IAM Vulnerable, held out from development: escalations found, unknown, missed and false alarms.
- Joined against separate: each Acme finding checked with one input layer withheld.
- Scale: a synthetic 10,000-principal account (`scripts/bench_scale.py`).
- Public workflow census of repositories that assume an AWS role through OIDC (`scripts/census.py`).
- Incident replays in `fixtures/incidents` ([eval/incidents/README.md](../../eval/incidents/README.md)).

## Not covered

- No test runs against a live AWS account or a live GitHub organisation. Foothold reads exports only.
- The hosted Render services themselves are not tested in CI. The `docker` job runs the same image locally in CI, and `test_deploy.py` checks the Dockerfile and `render.yaml`.
- Web pages have unit tests for their data and logic, not browser tests.
