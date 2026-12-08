import type { Layer } from "@/lib/types";

export interface MassifMeta {
  layers: Layer[];
  contour_spacing: number;
  ledge_heights: number[];
  ground: number;
  rings_deg: number[][];
  height: { size: number; extent: number; min: number; max: number; file: string; encoding: "uint16-le" };
}

export function decodeHeights(buf: ArrayBuffer, meta: MassifMeta): Float32Array {
  const { size, min, max } = meta.height;
  const view = new DataView(buf);
  const out = new Float32Array(size * size);
  const span = (max - min) / 65535;
  for (let i = 0; i < out.length; i++) out[i] = min + view.getUint16(i * 2, true) * span;
  return out;
}

export class Massif {
  readonly meta: MassifMeta;
  readonly heights: Float32Array;

  constructor(meta: MassifMeta, heights: Float32Array) {
    this.meta = meta;
    this.heights = heights;
  }

  get ledges(): number { return this.meta.rings_deg.length; }

  /** Outer radius of ledge k at angle phi (radians, 0 faces +Z). */
  ring(k: number, phi: number): number {
    const row = this.meta.rings_deg[k];
    let d = (phi * 180) / Math.PI + 180;
    d = ((d % 360) + 360) % 360;
    const i = Math.floor(d);
    const t = d - i;
    return row[i] * (1 - t) + row[i + 1] * t;
  }

  /** Middle of ledge k between its outer ring and the next ledge's ring (summit: half its radius). */
  ledgeMid(k: number, phi: number): number {
    const inner = k + 1 < this.ledges ? this.ring(k + 1, phi) : 0;
    return (this.ring(k, phi) + inner) / 2;
  }

  /** Terrain height at (x, z), bilinear in the height field, clamped at the edges. */
  height(x: number, z: number): number {
    const { size, extent } = this.meta.height;
    const fx = Math.min(size - 1, Math.max(0, ((x + extent) / (2 * extent)) * (size - 1)));
    const fz = Math.min(size - 1, Math.max(0, ((z + extent) / (2 * extent)) * (size - 1)));
    const i = Math.min(size - 2, Math.floor(fx));
    const j = Math.min(size - 2, Math.floor(fz));
    const tx = fx - i;
    const tz = fz - j;
    const h = this.heights;
    const a = h[j * size + i], b = h[j * size + i + 1], c = h[(j + 1) * size + i], d = h[(j + 1) * size + i + 1];
    return (a * (1 - tx) + b * tx) * (1 - tz) + (c * (1 - tx) + d * tx) * tz;
  }
}

export async function loadMassif(base = "/models"): Promise<Massif> {
  const meta = (await (await fetch(`${base}/massif.json`)).json()) as MassifMeta;
  const res = await fetch(`${base}/${meta.height.file}`);
  if (!res.ok) throw new Error(`Could not load ${meta.height.file}`);
  return new Massif(meta, decodeHeights(await res.arrayBuffer(), meta));
}
