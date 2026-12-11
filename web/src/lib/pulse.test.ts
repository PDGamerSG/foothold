import { describe, expect, it } from "vitest";
import {
  ALL, categoryOrder, countRisks, describePulseFilter, filterRisks, NO_PULSE_FILTER, parsePulse, pulseMarkdown, riskSpeech, severityLine,
  sourceLine,
} from "./pulse";

const FIXTURE = {
  store: "stores/example-meetings.rl",
  summary: { total: 3 },
  categories: {
    contradiction: { label: "A call says it is fixed; the graph still has the route", why: "Someone said it was fixed." },
    unrecorded_acceptance: { label: "Accepted on a call, not recorded", why: "No exception in the rules file." },
    undiscussed: { label: "Never discussed", why: "" },
  },
  risks: [
    {
      id: "P-1", category: "contradiction", severity: "high", score: 0.9,
      title: "Asha said the deploy role fix was done; F-1 is still reachable",
      reason: "The role still allows PassRole on every role.",
      finding: { id: "F-1", foothold: "Any GitHub user", jewel: "prod-db", verdict: "reachable", route: ["Any GitHub user", "build", "deploy", "prod-db"] },
      sources: [
        { kind: "meeting", meeting: "M-1", title: "Weekly review", date: "2026-11-24", utterance: "U-1", start: "00:01:12", speaker: "Asha", text: "The deploy role is fixed." },
        { kind: "evidence", file: "inputs/aws/authz.json", line: 120, excerpt: "iam:PassRole on *" },
        { kind: "config", file: "inputs/rules.yml", line: 72, excerpt: "" },
        { kind: "bogus" },
      ],
      cypher: "MATCH (u:Utterance) RETURN u",
    },
    {
      id: "P-2", category: "unrecorded_acceptance", severity: "medium", score: 0.5, title: "Accepted on a call.", reason: "Nobody wrote it down.",
      finding: null, sources: [], cypher: "",
    },
    { id: "P-3", category: "undiscussed", severity: "weird", title: "Never raised", reason: "No call named it.", finding: null, sources: [] },
  ],
  markdown: "# Foothold pulse\n",
};

const pulse = parsePulse(FIXTURE)!;

describe("parsePulse", () => {
  it("reads risks, categories and sources and drops what it does not know", () => {
    expect(pulse.risks.map((r) => r.id)).toEqual(["P-1", "P-2", "P-3"]);
    expect(pulse.risks[0].sources.map((s) => s.kind)).toEqual(["meeting", "evidence", "config"]);
    expect(pulse.risks[2].severity).toBe("low");
    expect(pulse.risks[2].cypher).toBe("");
    expect(pulse.risks[1].finding).toBeNull();
  });
  it("rejects a file that is not a pulse file", () => {
    expect(parsePulse(null)).toBeNull();
    expect(parsePulse({ meetings: [] })).toBeNull();
  });
  it("adds a category a risk names but the file does not describe", () => {
    const p = parsePulse({ risks: [{ id: "P-9", category: "expiring", severity: "low", title: "t", reason: "r" }] })!;
    expect(p.categories.expiring).toEqual({ label: "expiring", why: "" });
  });
});

describe("filters and counts", () => {
  it("filters by category and severity", () => {
    expect(filterRisks(pulse.risks, NO_PULSE_FILTER)).toHaveLength(3);
    expect(filterRisks(pulse.risks, { category: "contradiction", severity: ALL }).map((r) => r.id)).toEqual(["P-1"]);
    expect(filterRisks(pulse.risks, { category: ALL, severity: "medium" }).map((r) => r.id)).toEqual(["P-2"]);
    expect(filterRisks(pulse.risks, { category: "contradiction", severity: "low" })).toEqual([]);
  });
  it("counts by category and severity", () => {
    expect(countRisks(pulse.risks)).toEqual({
      byCategory: { contradiction: 1, unrecorded_acceptance: 1, undiscussed: 1 }, bySeverity: { high: 1, medium: 1, low: 1 },
    });
    expect(severityLine(pulse.risks)).toBe("1 high, 1 medium, 1 low");
    expect(severityLine([])).toBe("");
  });
  it("says the filters in words", () => {
    expect(describePulseFilter(NO_PULSE_FILTER, pulse.categories)).toBe("");
    expect(describePulseFilter({ category: "undiscussed", severity: "high" }, pulse.categories)).toBe("category: Never discussed, severity: high");
  });
});

describe("pulseMarkdown", () => {
  it("writes every risk grouped by category in the export's order, with its route and sources", () => {
    expect(pulseMarkdown(pulse, pulse.risks)).toBe([
      "# Foothold pulse",
      "",
      "3 risks from `stores/example-meetings.rl`: what the team said in calls, checked against the scan.",
      "",
      "## A call says it is fixed; the graph still has the route (1)",
      "",
      "Someone said it was fixed.",
      "",
      "### HIGH Asha said the deploy role fix was done; F-1 is still reachable",
      "",
      "The role still allows PassRole on every role.",
      "",
      "Route: Any GitHub user → build → deploy → prod-db",
      "",
      "- Weekly review, 2026-11-24 00:01:12, Asha: “The deploy role is fixed.”",
      "- `inputs/aws/authz.json:120` iam:PassRole on *",
      "- `inputs/rules.yml:72`",
      "",
      "## Accepted on a call, not recorded (1)",
      "",
      "No exception in the rules file.",
      "",
      "### MEDIUM Accepted on a call.",
      "",
      "Nobody wrote it down.",
      "",
      "",
      "## Never discussed (1)",
      "",
      "",
      "",
      "### LOW Never raised",
      "",
      "No call named it.",
      "",
    ].join("\n"));
  });
  it("writes only the visible risks and says which filters hid the rest", () => {
    const shown = filterRisks(pulse.risks, { category: "undiscussed", severity: ALL });
    const md = pulseMarkdown(pulse, shown, { filters: "category: Never discussed", total: 3 });
    expect(md).toContain("1 risk from `stores/example-meetings.rl`: what the team said in calls, checked against the scan.\n\nShowing 1 of 3 risks. Filters: category: Never discussed.\n");
    expect(md).toContain("### LOW Never raised");
    expect(md).not.toContain("Asha");
    expect(md).not.toContain("## A call says");
  });
  it("says so when nothing is visible", () => {
    expect(pulseMarkdown(pulse, [], { filters: "severity: high", total: 3 })).toMatch(/No risks match\.\n$/);
  });
  it("orders categories as the export does, whatever order the file lists them in", () => {
    const p = parsePulse({ categories: { undiscussed: {}, expiring: {}, contradiction: {}, custom: {} }, risks: [] })!;
    expect(categoryOrder(p)).toEqual(["contradiction", "expiring", "undiscussed", "custom"]);
  });
});

describe("text helpers", () => {
  it("writes a source without a line number", () => {
    expect(sourceLine({ kind: "evidence", file: "a.json", line: null, excerpt: "" })).toBe("`a.json`");
  });
  it("reads the title then the reason", () => {
    expect(riskSpeech({ title: "Accepted on a call.", reason: "Nobody wrote it down." })).toBe("Accepted on a call. Nobody wrote it down.");
  });
});
