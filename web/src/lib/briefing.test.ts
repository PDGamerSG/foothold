import { describe, expect, it } from "vitest";
import {
  acmeEvidenceUrl, briefFilename, briefMarkdown, briefSpeech, cypherBlock, mdEscape, mdLink, nodeHref, repoEvidenceUrl, repoHref, shortRepo,
  today, warningsByType, type Brief,
} from "./briefing";
import type { RepoCheck } from "./repos";

const brief = (over: Partial<Brief> = {}): Brief => ({
  title: "Security briefing: Acme example",
  intro: "A briefing is the one page to read first.",
  store: "Acme example (example data)",
  date: "2026-12-09",
  facts: [["Scan", "2026-12-08"]],
  headline: "13 routes from 7 footholds reach 2 crown jewels; 12 are reachable now, 1 unknown.",
  follow: "The fix plan closes 12 of them with 5 changes.",
  stats: [{ label: "Routes to a crown jewel", value: 13 }, { label: "Reachable now", value: 12 }],
  terms: [["Foothold", "Where an attacker starts."]],
  origin: "https://foothold.example",
  sections: [
    {
      title: "Crown jewels at risk", lead: "For each crown jewel: how many routes reach it.",
      items: [{ text: "acme-prod-customer-data", href: nodeHref("arn:aws:s3:::acme-prod-customer-data"), detail: "7 routes (7 reachable now)." }],
      source: "live from the hosted Relate store", cypher: "MATCH (f:Finding) RETURN count(f) AS routes",
    },
    {
      title: "Fix these first", ordered: true, more: { text: "Open the fix plan", href: "/plan" },
      items: [
        { text: "Remove lambda:UpdateFunctionCode from user priya", detail: "closes 6 routes.", evidence: [{ text: "aws/authz.json", href: acmeEvidenceUrl("aws/authz.json") }], evidenceLabel: "Edits" },
        { text: "Pin third-party-example/changed-files", detail: "closes 2 routes." },
      ],
      cypher: "MATCH (p:Plan) RETURN p", params: { key: "plan" },
    },
    { title: "Nothing here", items: [], empty: "No intended flows are declared." },
  ],
  ...over,
});

describe("briefMarkdown", () => {
  const md = briefMarkdown(brief());

  it("opens with the title, the date, which graph, the intro and the headline in bold", () => {
    expect(md.startsWith("# Security briefing: Acme example\n")).toBe(true);
    expect(md).toContain("- Date: 2026-12-09");
    expect(md).toContain("- Graph: Acme example (example data)");
    expect(md).toContain("- Scan: 2026-12-08");
    expect(md).toContain("A briefing is the one page to read first.");
    expect(md).toContain("**13 routes from 7 footholds reach 2 crown jewels; 12 are reachable now, 1 unknown.**");
    expect(md).toContain("- Reachable now: 12");
  });

  it("defines the words before the sections", () => {
    expect(md).toContain("## Words used here\n\n- **Foothold**: Where an attacker starts.");
    expect(md.indexOf("## Words used here")).toBeLessThan(md.indexOf("## Crown jewels at risk"));
  });

  it("makes site links absolute and keeps each section's order, lists and source", () => {
    expect(md).toContain("- [acme-prod-customer-data](https://foothold.example/node/arn%3Aaws%3As3%3A%3A%3Aacme-prod-customer-data): 7 routes (7 reachable now).");
    expect(md).toContain("1. Remove lambda:UpdateFunctionCode from user priya: closes 6 routes.");
    expect(md).toContain("2. Pin third-party-example/changed-files: closes 2 routes.");
    expect(md).toContain("More: [Open the fix plan](https://foothold.example/plan)");
    expect(md).toContain("*Answer: live from the hosted Relate store.*");
    expect(md.indexOf("## Crown jewels at risk")).toBeLessThan(md.indexOf("## Fix these first"));
  });

  it("lists evidence under its item as file links", () => {
    expect(md).toContain("   - Edits: [aws/authz.json](https://github.com/PDGamerSG/foothold/blob/main/fixtures/acme/aws/authz.json)");
    const ev = briefMarkdown(brief({ sections: [{ title: "Route", items: [{ text: "x", evidence: [{ text: "a.yml:3", href: "https://x.test/a#L3" }] }] }] }));
    expect(ev).toContain("  - Evidence: [a.yml:3](https://x.test/a#L3)");
  });

  it("says so when a section has nothing", () => {
    expect(md).toContain("## Nothing here\n\nNo intended flows are declared.");
  });

  it("ends with the Cypher of every section that has one, parameters first", () => {
    const appendix = md.slice(md.indexOf("## Appendix: the Cypher behind each section"));
    expect(appendix).toContain("### Crown jewels at risk\n\n```cypher\nMATCH (f:Finding) RETURN count(f) AS routes\n```");
    expect(appendix).toContain('```cypher\n:param key => "plan"\nMATCH (p:Plan) RETURN p\n```');
    expect(appendix).not.toContain("### Nothing here");
    expect(md.endsWith("```\n")).toBe(true);
    expect(md).not.toMatch(/\n{3,}/);
  });

  it("puts the headline's Cypher first in the appendix, with where its numbers came from", () => {
    const h = briefMarkdown(brief({ headlineSource: "live from the hosted Relate store", headlineCypher: "MATCH (f:Finding) RETURN count(f) AS routes" }));
    expect(h.indexOf("*Answer: live from the hosted Relate store.*")).toBeLessThan(h.indexOf("## Words used here"));
    expect(h.indexOf("### The short version")).toBeGreaterThan(h.indexOf("## Appendix"));
    expect(h.indexOf("### The short version")).toBeLessThan(h.indexOf("### Crown jewels at risk"));
  });

  it("leaves out the appendix when no section has Cypher", () => {
    const plain = briefMarkdown(brief({ sections: [{ title: "Read next", items: [{ text: "Risk queue", href: "/queue" }] }] }));
    expect(plain).not.toContain("Appendix");
    expect(plain).toContain("- [Risk queue](https://foothold.example/queue)");
  });
});

describe("Markdown text", () => {
  it("escapes what Markdown would read as markup, but keeps underscores inside words", () => {
    expect(mdEscape("allowed_non_write_users: \"*\"")).toBe("allowed_non_write_users: \"\\*\"");
    expect(mdEscape("secret GITHUB_TOKEN")).toBe("secret GITHUB_TOKEN");
    expect(mdEscape("_private and trailing_")).toBe("\\_private and trailing\\_");
    expect(mdEscape("[x](y) `code` <b>")).toBe("\\[x\\](y) \\`code\\` \\<b\\>");
    expect(mdEscape("two\nlines")).toBe("two lines");
  });
  it("keeps link targets whole", () => {
    expect(mdLink({ text: "a (b)", href: "https://x.test/a b(c)" }, "")).toBe("[a (b)](https://x.test/a%20b%28c%29)");
    expect(mdLink({ text: "plain" }, "https://x.test")).toBe("plain");
  });
  it("switches the fence when the Cypher holds one", () => {
    expect(cypherBlock("RETURN '```' AS x")).toBe("~~~~cypher\nRETURN '```' AS x\n~~~~");
  });
});

describe("links and names", () => {
  it("links repository evidence at the scanned commit, without the owner/name prefix the store adds", () => {
    expect(repoEvidenceUrl("o/r", "abc", "o/r/.github/workflows/ci.yml", 12)).toBe("https://github.com/o/r/blob/abc/.github/workflows/ci.yml#L12");
    expect(repoEvidenceUrl("o/r", "", ".github/workflows/ci.yml", null)).toBe("https://github.com/o/r/blob/HEAD/.github/workflows/ci.yml");
  });
  it("names repositories and files", () => {
    expect(repoHref("PDGamerSG/flagsmith")).toBe("/repos/flagsmith");
    expect(shortRepo("PDGamerSG/flagsmith")).toBe("flagsmith");
    expect(acmeEvidenceUrl("foothold.yml", 26)).toBe("https://github.com/PDGamerSG/foothold/blob/main/fixtures/acme/foothold.yml#L26");
    expect(briefFilename("acme", "2026-12-09")).toBe("foothold-briefing-acme-2026-12-09.md");
    expect(today(new Date(2026, 11, 9, 23, 30))).toBe("2026-12-09");
  });
});

describe("warningsByType", () => {
  const check = (id: string, severity: RepoCheck["severity"], file = "w.yml", line: number | null = 3): RepoCheck =>
    ({ id, severity, title: id, job: "j", file, line, detail: `${id} detail` });
  const repos = [
    { repo: "o/a", sha: "s1", checks: [check("unpinned-action", "medium"), check("unpinned-action", "medium"), check("no-permissions", "low")] },
    { repo: "o/b", sha: "s2", checks: [check("unpinned-action", "medium", "x.yml", 9), check("outsider-runs-code", "high")] },
    { repo: "o/c", sha: "s3", checks: [] },
  ];

  it("groups by kind, most severe first, then the most common", () => {
    const w = warningsByType(repos);
    expect(w.map((x) => x.id)).toEqual(["outsider-runs-code", "unpinned-action", "no-permissions"]);
    expect(w[1]).toMatchObject({ count: 3, repos: [{ repo: "o/a", count: 2 }, { repo: "o/b", count: 1 }] });
  });
  it("keeps the first place each kind was seen, to link to", () => {
    expect(warningsByType(repos)[1].example).toEqual({ repo: "o/a", sha: "s1", file: "w.yml", line: 3, detail: "unpinned-action detail" });
  });
  it("is empty with no checks", () => {
    expect(warningsByType([{ repo: "o/c", sha: "", checks: [] }])).toEqual([]);
  });
});

describe("briefSpeech", () => {
  it("reads the headline and the sentence after it", () => {
    expect(briefSpeech({ intro: "Intro.", headline: "13 routes reach a crown jewel.", follow: "Fix three things first." }))
      .toBe("13 routes reach a crown jewel. Fix three things first.");
  });
  it("reads the introduction while the headline is still counted", () => {
    expect(briefSpeech({ intro: "Intro.", headline: "Counting routes…" })).toBe("Intro.");
    expect(briefSpeech(null)).toBe("The briefing has not loaded yet.");
  });
});
