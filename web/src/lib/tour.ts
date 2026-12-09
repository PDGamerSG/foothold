// The "Start here" tour: six stops in a fixed order, the stop in the address (?step=3) so a link can point at one,
// and a note in session storage so a reader who opens a full page from the tour can come back to the same stop.
import { useSyncExternalStore } from "react";

export const STOPS = [
  { id: "question", title: "The question", short: "What Foothold answers" },
  { id: "graph", title: "One graph", short: "Every layer joined" },
  { id: "route", title: "One route", short: "Hop by hop, with proof" },
  { id: "pull-request", title: "A pull request", short: "Checked before merge" },
  { id: "fix", title: "The fix", short: "Tested on a copy" },
  { id: "yours", title: "Your code", short: "Real repositories" },
] as const;

export type StopId = (typeof STOPS)[number]["id"];

/** `?step=` as a 0-based index into STOPS; anything missing or out of range is the first stop. */
export function stepFromSearch(search: string): number {
  const n = Number.parseInt(new URLSearchParams(search).get("step") ?? "", 10);
  return Number.isInteger(n) && n >= 1 && n <= STOPS.length ? n - 1 : 0;
}

/** The 1-based address of a stop, clamped to the tour. */
export const tourHref = (index: number) => `/tour?step=${Math.min(Math.max(index, 0), STOPS.length - 1) + 1}`;

const KEY = "foothold.tour";
const listeners = new Set<() => void>();

function readSaved(): number | null {
  try {
    const v = sessionStorage.getItem(KEY);
    if (v === null) return null;
    const n = Number.parseInt(v, 10);
    return Number.isInteger(n) && n >= 0 && n < STOPS.length ? n : null;
  } catch {
    return null;
  }
}

let saved: number | null = typeof window === "undefined" ? null : readSaved();

/** Remember the stop a reader left from, or forget it (null) when they finish or dismiss the reminder. */
export function rememberStop(index: number | null) {
  saved = index;
  try {
    if (index === null) sessionStorage.removeItem(KEY);
    else sessionStorage.setItem(KEY, String(index));
  } catch { /* storage blocked: the reminder lasts for this page only */ }
  listeners.forEach((l) => l());
}

/** The stop a reader left the tour from, if any. */
export function useSavedStop(): number | null {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => { listeners.delete(l); }; },
    () => saved,
    () => null,
  );
}

/** Which of Foothold's layers a store label belongs to, for the graph stop's tiles. */
export const LABEL_LAYER: Record<string, "people" | "github" | "aws" | "agents" | "findings" | "proof"> = {
  Identity: "people", Credential: "people",
  Repo: "github", Workflow: "github", Job: "github", Action: "github",
  Principal: "aws", Policy: "aws", Resource: "aws",
  Agent: "agents", McpServer: "agents",
  Finding: "findings", Fix: "findings", Plan: "findings", IntendedFlow: "findings", Exception: "findings", Technique: "findings", Scan: "findings",
  Evidence: "proof", SourceFile: "proof",
};

export const LAYER_TEXT: Record<"people" | "github" | "aws" | "agents", { title: string; what: string }> = {
  people: { title: "People and machines", what: "Who holds which login or key: staff, laptops, build boxes." },
  github: { title: "GitHub Actions", what: "Repositories, workflows and the jobs anyone can make run." },
  aws: { title: "AWS IAM", what: "Roles, users, policies and the data they can read." },
  agents: { title: "AI agents", what: "Coding agents, the MCP servers they start and what those hold." },
};

/** Store label counts grouped into the four input layers, in a fixed order; other labels are left out. */
export function layerTotals(rows: [string, number][]): { layer: keyof typeof LAYER_TEXT; count: number }[] {
  const totals = new Map<keyof typeof LAYER_TEXT, number>([["people", 0], ["github", 0], ["aws", 0], ["agents", 0]]);
  for (const [label, count] of rows) {
    const layer = LABEL_LAYER[label];
    if (layer && totals.has(layer as keyof typeof LAYER_TEXT)) {
      const k = layer as keyof typeof LAYER_TEXT;
      totals.set(k, (totals.get(k) ?? 0) + count);
    }
  }
  return [...totals].map(([layer, count]) => ({ layer, count }));
}
