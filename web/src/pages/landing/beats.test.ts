import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import raw from "../../../public/data/acme.json";
import type { SiteData } from "@/lib/types";
import { hopFocus } from "@/scene/camera";
import { computeLayout } from "@/scene/layout";
import { decodeHeights, Massif, type MassifMeta } from "@/scene/massif";
import { BEATS, beatAt, beatIndex, landingShots, shotAt, type Shot } from "./beats";

const shots: Shot[] = [
  { eye: [0, 0, 10], target: [0, 0, 0] },
  { eye: [10, 0, 0], target: [1, 1, 1] },
];

describe("shotAt", () => {
  it("returns the exact shot on whole beats and clamps outside", () => {
    expect(shotAt(shots, 0)).toEqual(shots[0]);
    expect(shotAt(shots, 1)).toEqual(shots[1]);
    expect(shotAt(shots, -3)).toEqual(shots[0]);
    expect(shotAt(shots, 9)).toEqual(shots[1]);
  });
  it("eases between beats (smoothstep, so the midpoint is halfway)", () => {
    const mid = shotAt(shots, 0.5);
    expect(mid.eye[0]).toBeCloseTo(5, 6);
    expect(shotAt(shots, 0.25).eye[0]).toBeLessThan(2.5);
  });
});

describe("beatAt", () => {
  const at = (name: (typeof BEATS)[number], centre: number) => ({ beat: beatIndex(name), centre });
  it("is a mark's own beat when that mark is at the middle, and clamps outside", () => {
    const marks = [at("hero", 100), at("face", 300), at("pitch1", 500)];
    expect(beatAt(300, marks)).toBe(1);
    expect(beatAt(400, marks)).toBeCloseTo(1.5, 9);
    expect(beatAt(0, marks)).toBe(0);
    expect(beatAt(900, marks)).toBe(BEATS.indexOf("pitch1"));
  });
  it("keys beats by name, so a missing section does not shift the later ones", () => {
    // No route section (no pitches, no cut): the plan is still the plan beat, not the third mark.
    const marks = [at("hero", 0), at("face", 200), at("plan", 400), at("pr", 600)];
    expect(beatAt(400, marks)).toBe(BEATS.indexOf("plan"));
    expect(beatAt(600, marks)).toBe(BEATS.indexOf("pr"));
    expect(beatAt(300, marks)).toBeCloseTo((1 + BEATS.indexOf("plan")) / 2, 9);
  });
  it("ignores names that are not beats", () => {
    expect(beatIndex("nope")).toBe(-1);
    expect(beatIndex(undefined)).toBe(-1);
  });
});

describe("landingShots", () => {
  const data = raw as unknown as SiteData;
  const dir = path.resolve(__dirname, "../../../public/models");
  const meta = JSON.parse(readFileSync(path.join(dir, "massif.json"), "utf8")) as MassifMeta;
  const b = readFileSync(path.join(dir, "massif-height.bin"));
  const massif = new Massif(meta, decodeHeights(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength), meta));
  const layout = computeLayout(data.graph, massif);
  const edges = data.findings.find((f) => f.id === "F-5b7793")!.hops.map((h) => h.id);

  it("gives one finite shot per beat", () => {
    const all = landingShots(layout, edges);
    expect(all).toHaveLength(BEATS.length);
    for (const s of all) for (const v of [...s.eye, ...s.target]) expect(Number.isFinite(v)).toBe(true);
  });
  it("aims each pitch beat at its hop and the cut beat at the third hop", () => {
    const all = landingShots(layout, edges);
    edges.slice(0, 4).forEach((id, i) => expect(all[BEATS.indexOf("pitch1") + i].target).toEqual(hopFocus(layout, id)));
    expect(all[BEATS.indexOf("cut")].target).toEqual(hopFocus(layout, edges[2]));
  });
  it("repeats the last pitch when a route has fewer than four hops", () => {
    const all = landingShots(layout, edges.slice(0, 2));
    expect(all).toHaveLength(BEATS.length);
    expect(all[BEATS.indexOf("pitch4")]).toEqual(all[BEATS.indexOf("pitch2")]);
  });
});
