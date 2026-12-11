// The reader's own repositories: every repository they scan is kept in this browser (local storage), listed in the
// sidebar and on /repos, and opens again from its saved scan without waiting for GitHub. Nothing leaves the browser.
import { useSyncExternalStore } from "react";
import type { RepoResult, RepoSummary } from "./repos";

export interface MyRepo { repo: string; sha: string; summary: RepoSummary; workflows: number; jobs: number; scannedAt: number }

const LIST_KEY = "foothold.myRepos";
const resultKey = (repo: string) => `foothold.myRepo:${repo.toLowerCase()}`;
/** Most repositories kept; the oldest scan goes first. */
export const MAX_REPOS = 12;
const CHANGED = "foothold:my-repos";

function read(): MyRepo[] {
  try {
    const raw = localStorage.getItem(LIST_KEY);
    const v = raw ? (JSON.parse(raw) as MyRepo[]) : [];
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}

// useSyncExternalStore needs the same array back until the list changes.
let cache: MyRepo[] | null = null;
function snapshot(): MyRepo[] {
  cache ??= read();
  return cache;
}

function write(list: MyRepo[]) {
  cache = list;
  try { localStorage.setItem(LIST_KEY, JSON.stringify(list)); } catch { /* storage blocked: lasts for this visit */ }
  window.dispatchEvent(new Event(CHANGED));
}

function subscribe(fn: () => void) {
  const onStorage = (e: StorageEvent) => { if (e.key === LIST_KEY) { cache = null; fn(); } };
  window.addEventListener(CHANGED, fn);
  window.addEventListener("storage", onStorage); // another tab added or removed one
  return () => { window.removeEventListener(CHANGED, fn); window.removeEventListener("storage", onStorage); };
}

const EMPTY: MyRepo[] = [];

/** The reader's repositories, newest scan first. Re-renders when one is added or removed, in any tab. */
export function useMyRepos(): MyRepo[] {
  return useSyncExternalStore(subscribe, snapshot, () => EMPTY);
}

export const isMine = (repo: string) => snapshot().some((m) => m.repo.toLowerCase() === repo.toLowerCase());

/** Keep a scan: puts the repository at the top of the list and saves its full result for the next visit. */
export function saveMyRepo(r: RepoResult) {
  const entry: MyRepo = { repo: r.repo, sha: r.sha, summary: r.summary, workflows: r.workflows, jobs: r.jobs, scannedAt: Date.now() };
  const list = [entry, ...snapshot().filter((m) => m.repo.toLowerCase() !== r.repo.toLowerCase())];
  for (const old of list.slice(MAX_REPOS)) removeResult(old.repo);
  const kept = list.slice(0, MAX_REPOS);
  try {
    localStorage.setItem(resultKey(r.repo), JSON.stringify({ ...r, cached: false }));
  } catch {
    // Full: the list still names the repository; opening it scans again.
  }
  write(kept);
}

export function removeMyRepo(repo: string) {
  removeResult(repo);
  write(snapshot().filter((m) => m.repo.toLowerCase() !== repo.toLowerCase()));
}

function removeResult(repo: string) {
  try { localStorage.removeItem(resultKey(repo)); } catch { /* storage blocked */ }
}

/** The saved scan of one of the reader's repositories, or null. */
export function savedScan(repo: string): RepoResult | null {
  try {
    const raw = localStorage.getItem(resultKey(repo));
    return raw ? (JSON.parse(raw) as RepoResult) : null;
  } catch {
    return null;
  }
}

export const scanHref = (repo: string, fresh = false) => `/repos/scan?repo=${encodeURIComponent(repo)}${fresh ? "&fresh=1" : ""}`;

/** "just now", "5 minutes ago", "3 hours ago", "2 days ago". */
export function ago(t: number, now = Date.now()): string {
  const m = Math.floor((now - t) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} minute${m === 1 ? "" : "s"} ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} hour${h === 1 ? "" : "s"} ago`;
  const d = Math.floor(h / 24);
  return `${d} day${d === 1 ? "" : "s"} ago`;
}
