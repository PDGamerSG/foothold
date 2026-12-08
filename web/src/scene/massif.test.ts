import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { decodeHeights, Massif, type MassifMeta } from "./massif";

const dir = path.resolve(__dirname, "../../public/models");
const meta = JSON.parse(readFileSync(path.join(dir, "massif.json"), "utf8")) as MassifMeta;
const buf = readFileSync(path.join(dir, "massif-height.bin"));
const massif = new Massif(meta, decodeHeights(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), meta));

describe("Massif", () => {
  it("decodes one height per grid cell within the recorded range", () => {
    expect(massif.heights).toHaveLength(meta.height.size ** 2);
    expect(Math.min(...massif.heights)).toBeCloseTo(meta.height.min, 3);
    expect(Math.max(...massif.heights)).toBeCloseTo(meta.height.max, 3);
  });

  it("has five rings, outer ledges wider than inner ones", () => {
    expect(meta.rings_deg).toHaveLength(5);
    for (let k = 0; k < 4; k++) expect(massif.ring(k, 0)).toBeGreaterThan(massif.ring(k + 1, 0));
  });

  it("wraps the ring table at ±π", () => {
    for (let k = 0; k < 5; k++) expect(massif.ring(k, Math.PI)).toBeCloseTo(massif.ring(k, -Math.PI), 4);
  });

  it("puts the summit plateau near the top ledge height and the plain near the ground", () => {
    expect(Math.abs(massif.height(0, 0) - meta.ledge_heights[4])).toBeLessThan(0.15);
    expect(massif.height(0, 13)).toBeLessThan(meta.ledge_heights[0]);
  });

  it("puts each ledge's midline at that ledge's height", () => {
    for (let k = 0; k < 4; k++) {
      const r = massif.ledgeMid(k, 0.2);
      const h = massif.height(r * Math.sin(0.2), r * Math.cos(0.2));
      expect(Math.abs(h - meta.ledge_heights[k])).toBeLessThan(0.15);
    }
  });
});
