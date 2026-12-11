# Documentation

Start with the [README](../README.md) for what Foothold does and how to run it, and the [judge guide](../JUDGING.md) for each judging area with a command to check it. These pages go deeper.

| Page | What it covers |
| --- | --- |
| [Architecture](ARCHITECTURE.md) | The parts and how they call each other, the outside services, a pull request check step by step, the graph model and the deployment |
| [Design](design.md) | The question Foothold answers, the scope, three-valued verdicts, the full graph vocabulary, IAM evaluation, the rules and fix verification |
| [User guide](user-guide.md) | Each page of the web app and the offline viewer |
| [Command-line guide](cli.md) | Every command, with fixes, rehearsal in a transaction, repository scans, history, graph queries, access review and fleet summaries |
| [Pull request check](pull-request-check.md) | `foothold diff`, the GitHub Action and its inputs, Terraform plans and code scanning |
| [AI agents](agents.md) | Agent and MCP configuration as input, the agent rules, MCP servers on a scan, the pre-edit gate and the fix agent |
| [HTTP API](api/README.md) | Every endpoint of `foothold api`, edit and patch checks, and public repository scans |
| [Configuration](CONFIGURATION.md) | Every input file, accepted risk, OIDC subject format, environments, runners, AWS resources and environment variables |
| [Troubleshooting](TROUBLESHOOTING.md) | Problems the setup, scans, checks and deploys make likely, and their fixes |
| [Deployment](operations/deployment.md) | The two Render services, the custom domain and the fleet workflow |
| [Test plan](testing/test-plan.md) | What the test suite, the oracle and the evaluation check |
| [Threat model](security/threat-model.md) | What the hosted services expose and how they are limited |
| [Glossary](glossary.md) | The terms the code and the pages use |

The evaluation method and results live next to their data in [eval/README.md](../eval/README.md) and [eval/incidents/README.md](../eval/incidents/README.md).
