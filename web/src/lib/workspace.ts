// Which graph the reader is looking at: the Acme example (a made-up company) or the account's own repositories.
// Pages that can read either store follow this choice; the choice is remembered across visits, and `?db=` in the
// address sets it for a shared link.
import { useSyncExternalStore } from "react";
import type { Database } from "./live";

const KEY = "foothold.workspace";

export const WORKSPACES: Record<Database, { label: string; short: string; line: string; blurb: string; real: boolean }> = {
  acme: {
    label: "Acme example",
    short: "Acme",
    line: "A made-up company: every layer in one small graph.",
    blurb: "A made-up company, built so one small graph shows every layer: people, laptops, GitHub Actions, AWS IAM and two AI agents.",
    real: false,
  },
  repos: {
    label: "Your repositories",
    short: "Repositories",
    line: "Real public GitHub repositories in one graph.",
    blurb: "The account's public GitHub repositories, scanned and joined into one graph, so a shared foothold is one node.",
    real: true,
  },
};

const isDb = (v: unknown): v is Database => v === "acme" || v === "repos";

function initial(): Database {
  if (typeof window === "undefined") return "acme";
  const fromUrl = new URLSearchParams(window.location.search).get("db");
  if (isDb(fromUrl)) {
    try { localStorage.setItem(KEY, fromUrl); } catch { /* private mode: the choice lasts for this visit */ }
    return fromUrl;
  }
  try {
    const saved = localStorage.getItem(KEY);
    if (isDb(saved)) return saved;
  } catch { /* storage blocked */ }
  return "acme";
}

let current: Database = initial();
const listeners = new Set<() => void>();

export function setWorkspace(db: Database) {
  if (db === current) return;
  current = db;
  try { localStorage.setItem(KEY, db); } catch { /* storage blocked */ }
  listeners.forEach((l) => l());
}

export function getWorkspace(): Database {
  return current;
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => { listeners.delete(l); };
};

/** The graph pages read from, and a setter. Every component using it re-renders when it changes. */
export function useWorkspace(): [Database, (db: Database) => void] {
  const db = useSyncExternalStore(subscribe, getWorkspace, () => "acme" as Database);
  return [db, setWorkspace];
}
