// The self-playing demo: eleven scenes, about two minutes in all, each with the line a narrator would say.
// Every number in a line comes from the scan data, so the demo and the rest of the site never disagree.
import { bestFix, closesCount } from "@/lib/data";
import type { SiteData } from "@/lib/types";
import { plural } from "@/lib/words";
import { example, fixOutcomes } from "@/pages/how/explain";

export const SCENES = [
  { id: "problem", title: "The problem", seconds: 11 },
  { id: "read", title: "Read the files", seconds: 10 },
  { id: "graph", title: "One graph", seconds: 10 },
  { id: "routes", title: "Every route", seconds: 11 },
  { id: "evidence", title: "Proof per hop", seconds: 12 },
  { id: "fixes", title: "Tested fixes", seconds: 13 },
  { id: "plan", title: "One plan", seconds: 11 },
  { id: "pull-request", title: "Pull request", seconds: 12 },
  { id: "agent", title: "Coding agent", seconds: 11 },
  { id: "workflow", title: "Where it runs", seconds: 12 },
  { id: "try", title: "Try it", seconds: 7 },
] as const;

export type SceneId = (typeof SCENES)[number]["id"];

export const TOTAL_SECONDS = SCENES.reduce((s, x) => s + x.seconds, 0);

/** `?scene=` as an index into SCENES; anything unknown is the first scene. */
export function sceneFromSearch(search: string): number {
  const id = new URLSearchParams(search).get("scene");
  const i = SCENES.findIndex((s) => s.id === id);
  return i < 0 ? 0 : i;
}

/** Seconds from the start of the demo to the start of a scene. */
export const startOf = (index: number): number => SCENES.slice(0, index).reduce((s, x) => s + x.seconds, 0);

/** Where a moment of the demo falls: the scene and how far into it (0 to 1). Past the end is the last scene, done. */
export function at(seconds: number): { index: number; t: number } {
  let left = Math.max(0, seconds);
  for (let i = 0; i < SCENES.length; i++) {
    const d = SCENES[i].seconds;
    if (left < d) return { index: i, t: left / d };
    left -= d;
  }
  return { index: SCENES.length - 1, t: 1 };
}

/** "1:05" for 65 seconds. */
export const clock = (seconds: number): string => {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** How much of a list of n items to show at time t, with the last item in by `end` of the scene. */
export const revealed = (t: number, n: number, start = 0.08, end = 0.7): number =>
  n <= 0 ? 0 : t >= end ? n : t < start ? 0 : Math.min(n, 1 + Math.floor(((t - start) / (end - start)) * n));

/** What the narrator says in each scene. Written for reading aloud: one or two short sentences. */
export function narration(data: SiteData): Record<SceneId, string> {
  const { stats } = data;
  const ex = example(data);
  const f = ex?.finding;
  const best = f ? bestFix(f) : undefined;
  const outcomes = f ? fixOutcomes(f) : null;
  const breaks = outcomes?.breaks.length ?? 0;
  const pr = data.pr_example;
  const steps = data.plan?.steps.length ?? stats.plan_patches;
  return {
    problem: f
      ? `Four settings, reviewed by four people in four tools. Each one looks fine. Together they let ${f.foothold.name.toLowerCase()} read ${f.jewel.name}.`
      : "Each setting looks fine on its own. Together they open a route to production data.",
    read: "Foothold reads the files a company already has: workflows, an IAM export, declared identities, AI-agent settings and a short policy file. No AWS account, token or API key.",
    graph: `It joins them into one Relate graph: ${stats.nodes} nodes and ${stats.edges} edges, from the people who start to the data at the end.`,
    routes: `One graph query walks every layer at once. On this example it finds ${stats.routes} attack paths${stats.all_routes ? `, ${stats.all_routes} routes in all` : ""}: ${stats.reachable} reachable and ${stats.unknown} it cannot decide, so it says unknown.`,
    evidence: f
      ? `Every hop cites the file and line it comes from. ${f.hops.length} hops, ${f.hops.length} pieces of evidence, nothing guessed.`
      : "Every hop cites the file and line it comes from.",
    fixes: f && best
      ? `Each fix is a real edit to a copy of the files, scanned again from scratch. ${breaks} of ${f.fixes.length} candidates close the route but break the deploy, so they are rejected. The winner closes ${closesCount(best)} ${plural(closesCount(best), "path")} and breaks nothing.`
      : "Each fix is a real edit to a copy of the files, scanned again. A fix that breaks an intended flow is rejected.",
    plan: `${steps} tested ${plural(steps, "patch", "patches")} close ${stats.closed_by_plan} of ${stats.routes} paths with ${stats.flows_broken} of ${stats.flows} intended flows broken. The last one is access a person's job needs, so it is recorded as accepted risk.`,
    "pull-request": pr
      ? `In a pull request, the GitHub Action scans the branch and its base. This change opens ${pr.opened} ${plural(pr.opened, "path")}, so the check fails and the comment names the tested fix.`
      : "In a pull request, the GitHub Action compares the branch with its base and fails when a route opens.",
    agent: "A coding agent gets the same check before its edit lands. This one adds an MCP server with a production profile: the hook denies the edit and says why.",
    workflow: "It runs where changes happen: in the agent's hook, in every pull request, on each merge to main, and from the command line or MCP any time.",
    try: "Everything you just saw is live on this site. Take the tour, open the dashboard, or try a pull request of your own.",
  };
}
