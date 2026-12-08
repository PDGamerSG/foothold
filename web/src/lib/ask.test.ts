import { describe, expect, it } from "vitest";
import raw from "../../public/data/acme.json";
import { EXAMPLES, mentions, route } from "./ask";
import type { SiteData } from "./types";

const data = raw as unknown as SiteData;
const r = (q: string) => route(q, data);

describe("route", () => {
  it("sends every example to a query in the catalog", () => {
    const names = new Set(data.queries.map((q) => q.name));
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
  it("routes topic words to their queries", () => {
    expect(r("Which fix closes the most routes?").query).toBe("fix-coverage");
    expect(r("Which fixes break the business?").query).toBe("fixes-that-break");
    expect(r("Where do the routes converge?").query).toBe("choke-points");
    expect(r("which single permission carries the most routes, a choke edge?").query).toBe("choke-edges");
    expect(r('which paths mention "PassRole"').params).toEqual({ text: "PassRole" });
    expect(r("hello").query).toBe("exposure");
  });
});

describe("mentions", () => {
  it("prefers a whole name to one of its words", () => {
    expect(mentions("prod-api-exec", data.graph.nodes)[0].name).toBe("prod-api-exec");
  });
});
