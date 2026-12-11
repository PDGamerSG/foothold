import { describe, expect, it } from "vitest";
import raw from "../../../public/data/acme.json";
import type { SiteData } from "@/lib/types";
import { at, clock, narration, revealed, SCENES, sceneFromSearch, startOf, TOTAL_SECONDS } from "./script";

const data = raw as unknown as SiteData;

describe("demo script", () => {
  it("runs about two minutes, the length of a submission video", () => {
    expect(TOTAL_SECONDS).toBeGreaterThanOrEqual(100);
    expect(TOTAL_SECONDS).toBeLessThanOrEqual(120);
  });

  it("has unique scene ids", () => {
    expect(new Set(SCENES.map((s) => s.id)).size).toBe(SCENES.length);
  });

  it("reads the scene from the address", () => {
    expect(sceneFromSearch("?scene=plan")).toBe(SCENES.findIndex((s) => s.id === "plan"));
    expect(sceneFromSearch("?scene=nope")).toBe(0);
    expect(sceneFromSearch("")).toBe(0);
  });

  it("maps a moment to its scene and back", () => {
    expect(at(0)).toEqual({ index: 0, t: 0 });
    const i = 3;
    expect(at(startOf(i)).index).toBe(i);
    expect(at(startOf(i) + SCENES[i].seconds / 2)).toEqual({ index: i, t: 0.5 });
    expect(at(TOTAL_SECONDS + 5)).toEqual({ index: SCENES.length - 1, t: 1 });
    expect(at(-3)).toEqual({ index: 0, t: 0 });
  });

  it("formats the clock", () => {
    expect(clock(0)).toBe("0:00");
    expect(clock(65.7)).toBe("1:05");
  });

  it("reveals list items over the scene, all of them by the end", () => {
    expect(revealed(0, 4)).toBe(0);
    expect(revealed(0.1, 4)).toBe(1);
    expect(revealed(0.7, 4)).toBe(4);
    expect(revealed(1, 4)).toBe(4);
    expect(revealed(0.5, 0)).toBe(0);
    for (let t = 0; t <= 1; t += 0.05) expect(revealed(t, 5)).toBeLessThanOrEqual(5);
  });

  it("takes every number in the narration from the scan", () => {
    const n = narration(data);
    const { stats } = data;
    expect(Object.keys(n)).toEqual(SCENES.map((s) => s.id));
    expect(n.graph).toContain(`${stats.nodes} nodes and ${stats.edges} edges`);
    expect(n.routes).toContain(`${stats.routes} attack paths`);
    expect(n.plan).toContain(`close ${stats.closed_by_plan} of ${stats.routes} paths`);
    expect(n["pull-request"]).toContain(`opens ${data.pr_example!.opened}`);
    for (const line of Object.values(n)) expect(line).not.toMatch(/undefined|NaN/);
  });
});
