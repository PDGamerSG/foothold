// What Foothold does today and what comes next. Shipped items link to the page or document that shows them, so a
// reader can check each one; planned items say why they matter, not when they ship.

export type Stage = "shipped" | "next" | "later";

export interface RoadmapItem { title: string; why: string; href?: string; area: Area }
export type Area = "graph" | "fixes" | "workflow" | "agents" | "coverage" | "evidence";

export const AREA_NAMES: Record<Area, string> = {
  graph: "Graph and queries",
  fixes: "Fixes",
  workflow: "Developer workflow",
  agents: "AI agents",
  coverage: "Coverage",
  evidence: "Evidence",
};

export const STAGES: { id: Stage; title: string; blurb: string }[] = [
  { id: "shipped", title: "Shipped", blurb: "Working today, in the repository and on this site." },
  { id: "next", title: "Next", blurb: "Small, concrete additions that build on what exists." },
  { id: "later", title: "Later", blurb: "What it takes to run Foothold on a real company's estate." },
];

export const ROADMAP: Record<Stage, RoadmapItem[]> = {
  shipped: [
    { area: "graph", title: "Four layers in one Relate graph", why: "Declared identities, GitHub Actions, AWS IAM and AI-agent settings joined, with file and line evidence on every edge.", href: "/explore" },
    { area: "graph", title: "Live queries on a hosted read-only store", why: "Every dashboard panel is one Cypher statement; ask in plain words or write your own.", href: "/dashboard" },
    { area: "fixes", title: "Fixes proven by rescanning edited copies", why: "A fix counts only when the route closes and every intended flow still works.", href: "/plan" },
    { area: "fixes", title: "Fix rehearsal in Relate transactions", why: "Each fix's cut is deleted in a transaction and rolled back, to show where graph surgery and a real rescan disagree.", href: "/evaluation" },
    { area: "workflow", title: "Pull request check", why: "A GitHub Action that comments the change, uploads SARIF, and fails on any new route, even on a path that was already open.", href: "/try" },
    { area: "workflow", title: "Risk queue, briefing and history", why: "Ranked routes and warnings, a one-page briefing, and when each route first appeared.", href: "/queue" },
    { area: "agents", title: "Pre-edit gate for coding agents", why: "Claude Code, Codex and Gemini CLI hooks deny an edit that opens a route.", href: "/agents" },
    { area: "agents", title: "MCP servers over the graph", why: "Relate's read-only MCP server and Foothold's own tools: paths, evidence, tested fixes, edit checks.", href: "/agents" },
    { area: "coverage", title: "Any public repository", why: "Scans a repository's workflows for routes to secrets, write tokens, cloud roles and runners.", href: "/repos" },
    { area: "evidence", title: "Held-out evaluation and an independent oracle", why: "IAM Vulnerable scenarios, a depth-first search that must find the same routes, and incident replays.", href: "/evaluation" },
    { area: "evidence", title: "Six incident replays, one from a real 2025 chain", why: "Includes UNC6426: a stolen GitHub token reaching AWS admin through an OIDC trust with no subject condition, rebuilt from public reports, with the tested fix that pins the subject.", href: "/evaluation" },
    { area: "evidence", title: "Backtest on real files from before an attack", why: "foothold repo --ref scans real repositories at their last commit before the tj-actions compromise: the route is found in two of three, and the miss is explained.", href: "https://github.com/PDGamerSG/foothold/blob/main/eval/backtests/README.md" },
    { area: "graph", title: "Export for BloodHound, Gephi and Neo4j", why: "The same attack graph in the tools security teams already use: foothold export.", href: "https://github.com/PDGamerSG/foothold/blob/main/docs/cli.md" },
  ],
  next: [
    { area: "coverage", title: "Default token permissions as a route", why: "The tj-actions backtest missed the reported target because its write token came from a repository setting; read that setting, or report the hop as unknown." },
    { area: "graph", title: "Relate 1.6: test a fix in one query", why: "Shortest paths that skip chosen relationships answer \"what if we cut this?\" without deleting anything." },
    { area: "graph", title: "Full-text search over evidence", why: "Find every hop that cites a file, action or permission through an index instead of a scan." },
    { area: "evidence", title: "Flat scanner versus graph", why: "Run a workflow linter on the same repositories and show how many of its findings actually reach production data." },
    { area: "graph", title: "Relate in the browser", why: "Open the example store in the page and toggle fixes in local transactions, with no server." },
  ],
  later: [
    { area: "workflow", title: "GitHub App for private repositories", why: "Install once; no base-branch fetch credentials to set up, and the tested patch commented on every pull request." },
    { area: "coverage", title: "Live AWS reader and many accounts", why: "Read IAM through a read-only role instead of exported files, and follow trust across accounts." },
    { area: "coverage", title: "Identities from the identity provider", why: "Import people, groups and machine identities from Okta, Entra ID or Google instead of a declared file." },
    { area: "coverage", title: "GitLab CI, Kubernetes, GCP and Azure", why: "The same graph and checks for the rest of the delivery path." },
    { area: "fixes", title: "Fixes written in Terraform", why: "Patch the infrastructure source that produced a policy, not only the exported policy." },
    { area: "workflow", title: "A fast default for large estates", why: "Check routes first and test fixes in the background, so the pull request check stays quick at 10,000 principals." },
  ],
};
