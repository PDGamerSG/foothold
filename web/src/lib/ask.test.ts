import { describe, expect, it } from "vitest";
import raw from "../../public/data/acme.json";
import { EXAMPLES, HISTORY_QUERY, mentions, route } from "./ask";
import type { SiteData } from "./types";

const data = raw as unknown as SiteData;
const r = (q: string) => route(q, data);

describe("route", () => {
  it("sends every example to a query in the catalog", () => {
    const names = new Set([...data.queries.map((q) => q.name), HISTORY_QUERY]);
    for (const q of EXAMPLES) expect(names.has(r(q).query), q).toBe(true);
  });
  it("finds the crown jewel a question names", () => {
    expect(r("Who can reach db-password?")).toMatchObject({ query: "who-can-reach", params: { jewel: expect.stringContaining("db-password") } });
    expect(r("who can read the customer data").params.jewel).toBe("arn:aws:s3:::acme-prod-customer-data");
  });
  it("reads a stolen laptop or token as a blast radius", () => {
    expect(r("What does Sam's laptop reach if it is stolen?")).toMatchObject({ query: "blast-radius", params: { key: "dev-sam" } });
    expect(r("if sam-github leaks, what can it get?").params.key).toBe("sam-github");
  });
  it("asks for routes between a foothold and a crown jewel", () => {
    expect(r("How does any GitHub user get to the customer data?")).toMatchObject({
      query: "ranked-routes", params: { foothold: "github:anyone", jewel: "arn:aws:s3:::acme-prod-customer-data" },
    });
  });
  it("asks for the lethal trifecta by name or by what it does", () => {
    expect(r("Which agents have the lethal trifecta?").query).toBe("lethal-trifecta");
    expect(r("Can an agent be made to exfiltrate data?").query).toBe("lethal-trifecta");
    expect(r("if sam-github leaks, what can it get?").query).toBe("blast-radius");
  });
  it("answers questions about time from the history store", () => {
    expect(r("When did Lena's laptop first reach the customer data?")).toMatchObject({ query: HISTORY_QUERY, params: { id: "F-1df10a" } });
    expect(r("Which paths keep coming back?")).toMatchObject({ query: HISTORY_QUERY, params: {} });
    expect(r("Has any GitHub user been open before to the customer data?").params.id).toBe("F-5b7793");
    // Route questions without a time word still go to the live graph.
    expect(r("How does any GitHub user get to the customer data?").query).toBe("ranked-routes");
  });
  it("routes topic words to their queries", () => {
    expect(r("Which fix closes the most routes?").query).toBe("fix-coverage");
    expect(r("Which fixes break the business?").query).toBe("fixes-that-break");
    expect(r("Where do the routes converge?").query).toBe("choke-points");
    expect(r("which single permission carries the most routes, a choke edge?").query).toBe("choke-edges");
    expect(r('which paths mention "PassRole"').params).toEqual({ text: "PassRole" });
    expect(r("hello").query).toBe("exposure");
  });
  it("says so when the graph cannot answer, instead of answering something else silently", () => {
    expect(r("Which fix closes the most routes?").caveat).toBeUndefined();
    expect(r("Who can reach db-password?").caveat).toBeUndefined();
    expect(r("hello").caveat).toMatch(/did not match/);
    expect(r("Who can reach the payments database?").caveat).toMatch(/Nothing in the Acme graph matches/);
    expect(r("Which npm dependencies have a CVE?").caveat).toMatch(/not package vulnerabilities/);
    expect(r("Who can reach the Kubernetes cluster?").caveat).toMatch(/not one of its inputs/);
  });
});

describe("mentions", () => {
  it("prefers a whole name to one of its words", () => {
    expect(mentions("prod-api-exec", data.graph.nodes)[0].name).toBe("prod-api-exec");
  });
});
