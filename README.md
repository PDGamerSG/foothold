# Foothold

**Does this pull request widen who can reach production data, and which fix keeps the deployment working?**

Foothold joins three layers that are usually checked separately (developer identities, GitHub Actions workflows and AWS IAM) into one [Relate](https://relatedb.ai) graph. It finds every path from a foothold (a developer laptop, an untrusted pull request) to a crown-jewel resource, shows the source evidence for every hop, and tests candidate fixes on copies of the inputs before recommending one.

Status: under active development for the Relate by Neo4j Hackathon 2026. See [docs/design.md](docs/design.md).

## Quick start

```bash
uv sync
uv run foothold --help
```

## License

Apache-2.0. Escalation technique metadata comes from [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) (Apache-2.0, Datadog Security Labs); see [NOTICE](NOTICE).
