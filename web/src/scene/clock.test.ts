import { describe, expect, it } from "vitest";
import { steadyDelta } from "./clock";

describe("steadyDelta", () => {
  it("keeps real frame times, slow ones included", () => {
    expect(steadyDelta(1 / 60)).toBeCloseTo(1 / 60, 9);
    expect(steadyDelta(1 / 20)).toBeCloseTo(1 / 20, 9); // 20 fps: animations keep their duration
  });
  it("caps a long frame at 0.1 s", () => {
    expect(steadyDelta(0.2)).toBe(0.1);
  });
  it("treats an idle gap as one 60 Hz frame", () => {
    expect(steadyDelta(0.26)).toBeCloseTo(1 / 60, 9);
    expect(steadyDelta(30)).toBeCloseTo(1 / 60, 9);
  });
});
