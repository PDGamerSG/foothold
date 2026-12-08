import { describe, expect, it } from "vitest";
import { viewFrom } from "./camera";

describe("viewFrom", () => {
  it("places the eye at the given distance from the target", () => {
    const eye = viewFrom([1, 2, 3], 10, 0.5, 0.3);
    expect(Math.hypot(eye[0] - 1, eye[1] - 2, eye[2] - 3)).toBeCloseTo(10, 6);
  });
  it("looks from +Z at azimuth 0 and from above at positive elevation", () => {
    const eye = viewFrom([0, 0, 0], 5, 0.4, 0);
    expect(eye[2]).toBeGreaterThan(0);
    expect(eye[1]).toBeGreaterThan(0);
    expect(eye[0]).toBeCloseTo(0, 6);
  });
});
