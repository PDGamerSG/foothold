import { describe, expect, it } from "vitest";
import { capitalize, numberWord, plural } from "./words";

describe("numberWord", () => {
  it("spells 0 to 12 as words", () => {
    expect(numberWord(0)).toBe("zero");
    expect(numberWord(1)).toBe("one");
    expect(numberWord(4)).toBe("four");
    expect(numberWord(5)).toBe("five");
    expect(numberWord(12)).toBe("twelve");
  });
  it("keeps digits past twelve, for negatives and for fractions", () => {
    expect(numberWord(13)).toBe("13");
    expect(numberWord(-1)).toBe("-1");
    expect(numberWord(2.5)).toBe("2.5");
  });
});

describe("plural and capitalize", () => {
  it("picks the singular only for exactly one", () => {
    expect(plural(1, "route")).toBe("route");
    expect(plural(0, "route")).toBe("routes");
    expect(plural(4, "flow")).toBe("flows");
    expect(plural(2, "policy", "policies")).toBe("policies");
  });
  it("capitalizes the first letter only", () => {
    expect(capitalize("five ledges")).toBe("Five ledges");
    expect(capitalize("")).toBe("");
  });
});
