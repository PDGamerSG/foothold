import { describe, expect, it } from "vitest";
import { compareRevisions, formatWhen, openAt, parseHistory, routesAt } from "./history";

const RAW = {
  first_seen: { A: "r1", B: "r1", C: "r3" },
  closed_in: { B: "r2" },
  revisions: [
    { revision: "r3", at: "2026-12-07T20:36:44+00:00", open: 2, opened: 1, closed: 0 },
    { revision: "r1", at: "2026-12-01T10:10:23+00:00", open: 2, opened: 2, closed: 0 },
    { revision: "r2", at: "2026-12-02T08:28:27+00:00", open: 1, opened: 0, closed: 1 },
  ],
};

describe("history", () => {
  it("reads the export and orders revisions in time", () => {
    const h = parseHistory(RAW);
    expect(h?.revisions.map((r) => r.revision)).toEqual(["r1", "r2", "r3"]);
    expect(parseHistory(null)).toBeNull();
    expect(parseHistory({ revisions: [] })).toBeNull();
    expect(parseHistory({ revisions: [{ at: "x" }] })).toBeNull();
  });

  it("knows what was open at each revision, including closed routes", () => {
    const h = parseHistory(RAW)!;
    expect(openAt(h, "A", 0)).toBe(true);
    expect(openAt(h, "B", 0)).toBe(true);
    expect(openAt(h, "B", 1)).toBe(false);
    expect(openAt(h, "C", 1)).toBe(false);
    expect(openAt(h, "C", 2)).toBe(true);
    expect(openAt(h, "unknown-route", 2)).toBe(false);
    expect(routesAt(h, ["A", "B", "C"], 2)).toEqual([{ id: "A", isNew: false }, { id: "C", isNew: true }]);
  });

  it("compares two revisions in either order", () => {
    const h = parseHistory(RAW)!;
    expect(compareRevisions(h, ["A", "B", "C"], 0, 2)).toEqual({ opened: ["C"], closed: ["B"], stayed: 1 });
    expect(compareRevisions(h, ["A", "B", "C"], 2, 0)).toEqual({ opened: ["C"], closed: ["B"], stayed: 1 });
    expect(compareRevisions(h, ["A", "B", "C"], 1, 1)).toEqual({ opened: [], closed: [], stayed: 1 });
  });

  it("formats times in UTC and leaves non-dates alone", () => {
    expect(formatWhen("2026-12-07T20:36:44+00:00")).toBe("7 Dec 2026, 20:36 UTC");
    expect(formatWhen("soon")).toBe("soon");
  });
});
