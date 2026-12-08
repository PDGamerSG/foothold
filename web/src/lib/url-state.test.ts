import { describe, expect, it } from "vitest";
import { DEFAULT_URL, parseExploreUrl, serializeExploreUrl } from "./url-state";

describe("explore URL state", () => {
  it("parses a shared link", () => {
    expect(parseExploreUrl("?route=F-5b7793&pitch=2&cut=1&view=flat")).toEqual({
      route: "F-5b7793", pitch: 2, cut: true, node: null, view: "flat",
    });
  });
  it("falls back to defaults for missing or bad values", () => {
    expect(parseExploreUrl("?pitch=-4&view=vr&cut=yes")).toEqual(DEFAULT_URL);
  });
  it("round-trips and omits defaults", () => {
    const s = { ...DEFAULT_URL, route: "F-5b7793", pitch: 1 };
    expect(serializeExploreUrl(s)).toBe("?route=F-5b7793&pitch=1");
    expect(parseExploreUrl(serializeExploreUrl(s))).toEqual(s);
    expect(serializeExploreUrl(DEFAULT_URL)).toBe("");
  });
});
