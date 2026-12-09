// The Acme example's history across revisions: `foothold history` copies each scan into an append-only Relate store
// and records when every route was first seen, closed and reopened; scripts/export_site_data.py writes the summary
// into acme.json. This file reads it and answers "what was open at revision R" and "what changed between A and B".

export interface Revision { revision: string; at: string; open: number; opened: number; closed: number }
export interface History {
  revisions: Revision[];
  /** route id → the revision it was first seen in */
  first_seen: Record<string, string>;
  /** route id → the revision it was closed in, when the export has it */
  closed_in: Record<string, string>;
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const strings = (v: unknown): Record<string, string> =>
  isRecord(v) ? Object.fromEntries(Object.entries(v).filter((e): e is [string, string] => typeof e[1] === "string")) : {};

/** The exported history, or null when the scan was exported without one. Revisions come back in time order. */
export function parseHistory(raw: unknown): History | null {
  if (!isRecord(raw) || !Array.isArray(raw.revisions)) return null;
  const revisions = raw.revisions
    .filter(isRecord)
    .map((r) => ({
      revision: String(r.revision ?? ""), at: String(r.at ?? ""),
      open: Number(r.open ?? 0), opened: Number(r.opened ?? 0), closed: Number(r.closed ?? 0),
    }))
    .filter((r) => r.revision !== "")
    .sort((a, b) => a.at.localeCompare(b.at));
  if (revisions.length === 0) return null;
  return { revisions, first_seen: strings(raw.first_seen), closed_in: strings(raw.closed_in) };
}

const indexOf = (h: History, rev: string | undefined) => (rev === undefined ? -1 : h.revisions.findIndex((r) => r.revision === rev));

/** Whether a route was open at the revision with this index. */
export function openAt(h: History, id: string, index: number): boolean {
  const first = indexOf(h, h.first_seen[id]);
  if (first < 0 || first > index) return false;
  const closed = indexOf(h, h.closed_in[id]);
  return closed < 0 || closed > index;
}

/** Routes open at a revision, each marked when it first appeared there. */
export function routesAt(h: History, ids: string[], index: number): { id: string; isNew: boolean }[] {
  const rev = h.revisions[index]?.revision;
  return ids.filter((id) => openAt(h, id, index)).map((id) => ({ id, isNew: h.first_seen[id] === rev }));
}

/** What changed between two revisions (in either order): routes opened, closed, and how many stayed open. */
export function compareRevisions(h: History, ids: string[], from: number, to: number) {
  const [a, b] = from <= to ? [from, to] : [to, from];
  const before = new Set(ids.filter((id) => openAt(h, id, a)));
  const after = new Set(ids.filter((id) => openAt(h, id, b)));
  return {
    opened: [...after].filter((id) => !before.has(id)),
    closed: [...before].filter((id) => !after.has(id)),
    stayed: [...after].filter((id) => before.has(id)).length,
  };
}

/** "8 Dec 2026, 20:36 UTC" from an ISO time; the input unchanged when it is not a date. */
export function formatWhen(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const day = d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return `${day}, ${time} UTC`;
}
