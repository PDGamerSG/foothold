// Landing copy derived from the scan data, so no number or name on the page is typed by hand.
import { routeKeys } from "@/lib/data";
import type { Finding, Fix, Layer, SiteData } from "@/lib/types";
import { capitalize, plural } from "@/lib/words";
import { rowOf } from "@/scene/layout";

/** The route the landing climbs: a pull request from any GitHub user to the customer-data bucket. */
export const HERO_ROUTE = "F-5b7793";

const LEDGE_NAMES: Record<Layer, string> = { identity: "Identity", agent: "Agents", ci: "CI", cloud: "Cloud", data: "Data" };

export interface LedgeRow { level: string; name: string; count: number; detail: string }

/** One row per ledge, summit first: its level, name, node count and what is on it. */
export function ledgeLegend(data: SiteData): LedgeRow[] {
  const { nodes, edges } = data.graph;
  const layerOf = new Map(nodes.map((n) => [n.key, n.layer] as const));
  const n = (k: number, one: string, many?: string) => `${k} ${plural(k, one, many)}`;
  const detail = (layer: Layer): string => {
    const on = nodes.filter((x) => x.layer === layer);
    switch (layer) {
      case "identity":
        return `${n(on.filter((x) => x.foothold).length, "foothold")}, ${n(on.filter((x) => x.label === "Credential").length, "credential")} they hold`;
      case "agent": {
        const agents = on.filter((x) => x.label === "Agent");
        const inCi = agents.filter((a) => edges.some((e) => e.src === a.key && layerOf.get(e.dst) === "ci")).length;
        const mcp = on.filter((x) => x.label === "McpServer").length;
        return `${n(agents.length, "coding agent")}${agents.length && inCi === agents.length ? " in CI" : ""}, ${n(mcp, "MCP server")}`;
      }
      case "ci": {
        const jobs = on.filter((x) => x.label === "Job");
        const oidc = jobs.filter((j) => edges.some((e) => e.src === j.key && e.type === "ASSUMES_VIA_OIDC")).length;
        const base = `${jobs.length} GitHub Actions ${plural(jobs.length, "job")}`;
        return oidc === jobs.length ? `${base} that get cloud tokens` : `${base}, ${oidc} get cloud tokens`;
      }
      case "cloud": {
        const roles = on.filter((x) => rowOf(x).row === "inner").length;
        const users = on.length - roles;
        const esc = edges.filter((e) => e.type === "CAN_ESCALATE_TO").length;
        return `${n(roles, "IAM role")} and ${n(users, "user")}, with ${n(esc, "escalation")}`;
      }
      default: {
        const jewels = on.filter((x) => x.crown_jewel);
        return `${n(jewels.length, "crown jewel")}: ${jewels.map((j) => j.name).join(", ")}`;
      }
    }
  };
  return data.graph.layers
    .map((layer, k) => ({
      level: `L${k}`, name: LEDGE_NAMES[layer] ?? capitalize(layer),
      count: nodes.filter((x) => x.layer === layer).length, detail: detail(layer),
    }))
    .reverse();
}

const ROLE_BY_HOP: Record<string, string> = {
  ASSUMES_VIA_OIDC: "OIDC role", CAN_ESCALATE_TO: "escalation", AUTHENTICATES_AS: "identity", CAN_INSTRUCT: "agent",
};

/** The workflow file behind a job key ("acme/web:.github/workflows/preview.yml#build" → "preview.yml"). */
const workflowFile = (key: string) => /([^/:#]+\.ya?ml)#/.exec(key)?.[1] ?? null;

export interface HoldCallout { key: string; name: string; layer: Layer; role: string }

/** A caption for every hold on the route: what part it plays in the climb. */
export function holdCallouts(f: Finding): HoldCallout[] {
  const keys = routeKeys(f);
  return keys.map((key, i) => {
    const node = i === 0 ? f.hops[0].src : f.hops[i - 1].dst;
    let role: string;
    if (i === 0) role = "foothold";
    else if (i === keys.length - 1) role = "crown jewel";
    else if (node.label === "Job") role = workflowFile(node.key) ?? "CI job";
    else role = ROLE_BY_HOP[f.hops[i - 1].type] ?? node.label.toLowerCase();
    return { key, name: node.name, layer: node.layer, role };
  });
}

const DIFF_HEADER = /^(diff --git |index |--- (a\/|\/dev\/null)|\+\+\+ (b\/|\/dev\/null)|@@ )/;

/** The changed lines of a unified diff, without its file and hunk headers. */
export const diffBody = (diff: string): string =>
  diff.split("\n").filter((l) => !DIFF_HEADER.test(l)).join("\n").replace(/\n+$/, "");

/** The (first) file a diff changes, without its folder. */
export const diffFile = (diff: string): string | null => {
  const m = /^\+\+\+ b\/(.+)$/m.exec(diff);
  return m ? m[1].split("/").pop()! : null;
};

/** Candidates that would cut the route but break an intended flow. */
export const rejectedFixes = (f: Finding, count = 2): Fix[] => f.fixes.filter((x) => x.status === "breaks-intended").slice(0, count);

export const breaksLabel = (fix: Fix): string => {
  const b = fix.broken_flows ?? [];
  return b.length === 1 ? `Breaks ${b[0]}` : `Breaks ${b.length} flows`;
};
