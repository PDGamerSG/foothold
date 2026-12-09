import { describe, expect, it } from "vitest";
import raw from "../../public/data/policies.json";
import { ordered, violationText, violations, type PolicyData } from "./policies";

const data = raw as unknown as PolicyData;

describe("guardrail policies", () => {
  it("ships the built-in policies with their recorded answers on Acme", () => {
    const ids = data.policies.map((p) => p.id);
    expect(ids).toContain("outsider-reaches-data");
    const outsider = data.policies.find((p) => p.id === "outsider-reaches-data")!;
    expect(outsider.status).toBe("fail");
    const rows = violations(outsider.fallback.columns, outsider.fallback.rows);
    expect(rows.some((v) => v.subject === "Any GitHub user" && v.target === "acme-prod-customer-data")).toBe(true);
  });
  it("reads violations by column name and writes one line each", () => {
    const [v] = violations(["x", "subject", "finding", "target", "detail"], [[1, "Any GitHub user", "F-1", "db", null]]);
    expect(v).toEqual({ subject: "Any GitHub user", target: "db", detail: "", finding: "F-1" });
    expect(violationText(v)).toBe("F-1: Any GitHub user → db");
    expect(violationText({ subject: "a", target: "", detail: "7", finding: "" })).toBe("a (7)");
  });
  it("puts failing and severe policies first", () => {
    const got = ordered([
      { id: "b", severity: "low" as const, failing: true },
      { id: "a", severity: "high" as const, failing: false },
      { id: "c", severity: "high" as const, failing: true },
    ]).map((x) => x.id);
    expect(got).toEqual(["c", "b", "a"]);
  });
});
