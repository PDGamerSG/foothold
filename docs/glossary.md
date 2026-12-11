# Glossary

| Term | Meaning |
| --- | --- |
| Foothold | A starting point an attacker could use: a developer or machine declared in `identities.yml`, any GitHub user (for public repositories), the maintainer of a third-party action or MCP server package used without an exact version, or an AI agent anyone can instruct. A `(:Identity {foothold: true})` node |
| Crown jewel | A resource that must not leak, declared in `foothold.yml`, such as a customer data bucket or a production database password. A `(:Resource {crown_jewel: true})` node |
| Route, path | A chain of attack relationships from a foothold to a crown jewel. Each link is one hop |
| Hop | One attack relationship on a route, such as "runs code in", "assumes via OIDC", "escalates to" or "can read", with the file and line behind it |
| Finding | One (foothold, crown jewel) pair with at least one route, stored as a `Finding` node with an ID such as `F-5b7793`. It keeps the best route as ordered `STEP` relationships |
| Verdict | `reachable` (every hop is proven by a file), `unknown` (a hop depends on something the files do not settle) or `unreachable` |
| Model-dependent | A hop that only works if an AI model follows injected text (`CAN_INSTRUCT`). Never `reachable`; reported as its own finding |
| Intended flow | Access the business needs, declared in `foothold.yml`, such as the deploy job reaching its database. A fix that breaks one is rejected |
| Tested fix | A candidate edit applied to a copy of the inputs and scanned again. `accepted` when it closes the route and keeps every intended flow, `breaks-intended` when it breaks one, `no-effect` when the route stays |
| Remediation plan | Accepted fixes picked greedily (the one that closes the most routes first) until they close every route, applied together to one copy and verified as one change |
| Choke point | A node or a single fact that many routes pass through. Cutting there closes several routes at once |
| Blast radius | Everything one identity, credential, job or role can reach |
| Accepted risk, exception | A finding declared in `foothold.yml` as known and accepted until a date, with a reason and an approver |
| Scope | What a scan loaded: identity and AWS sources, AWS inventory kinds, repositories with workflows, crown-jewel actions. A change that narrows it is "scope loss" |
| Evidence | A file, line and excerpt behind a fact. Every fact in the store is `EVIDENCED_BY` an `Evidence` node |
| Relate store | One `.rl` file written by the embedded Relate database. One scan writes one store |
| Acme | The fictional company in `fixtures/acme` used by every demo |
| Rehearsal | `foothold rehearse`: each fix's cut deleted inside a Relate transaction on a copy of the store, routes recounted, then rolled back |
| Fleet | Aggregate counts per project and revision published to Neo4j by `foothold fleet` |
