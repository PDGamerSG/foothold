export type View = "3d" | "flat" | "table";
export interface ExploreUrl { route: string | null; pitch: number; cut: boolean; node: string | null; view: View }
export const DEFAULT_URL: ExploreUrl = { route: null, pitch: 0, cut: false, node: null, view: "3d" };
const VIEWS: View[] = ["3d", "flat", "table"];

export function parseExploreUrl(search: string): ExploreUrl {
  const q = new URLSearchParams(search);
  const pitch = Number(q.get("pitch"));
  const view = q.get("view") as View;
  return {
    route: q.get("route") || null,
    pitch: Number.isInteger(pitch) && pitch > 0 ? pitch : 0,
    cut: q.get("cut") === "1",
    node: q.get("node") || null,
    view: VIEWS.includes(view) ? view : "3d",
  };
}

export function serializeExploreUrl(s: ExploreUrl): string {
  const q = new URLSearchParams();
  if (s.route) q.set("route", s.route);
  if (s.pitch) q.set("pitch", String(s.pitch));
  if (s.cut) q.set("cut", "1");
  if (s.node) q.set("node", s.node);
  if (s.view !== "3d") q.set("view", s.view);
  const out = q.toString();
  return out ? `?${out}` : "";
}
