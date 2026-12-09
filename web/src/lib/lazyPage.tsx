import { lazy, type ComponentType } from "react";

// Route components are props-agnostic here: wouter passes `params`, and each page declares its own.
type Page = ComponentType<any>;

export type LazyPage = Page & {
  /** Starts loading the page's chunk (once); resolves when it is in. */
  preload: () => Promise<unknown>;
};

/**
 * A route's page in its own chunk, like React.lazy, but once the chunk is in, the page renders straight away.
 * React.lazy suspends on the first render of each page even when its chunk has already downloaded, which shows
 * the Suspense fallback (a blank screen) for a moment on every first visit. With `preload` called ahead of time,
 * as App does for every page once the first one is on screen, a click never waits.
 */
export function lazyPage(load: () => Promise<{ default: Page }>): LazyPage {
  let loaded: Page | null = null;
  let pending: Promise<{ default: Page }> | null = null;
  const preload = () =>
    (pending ??= load().then(
      (m) => { loaded = m.default; return m; },
      (e: unknown) => { pending = null; throw e; }, // a failed download may be retried on the next visit
    ));
  const Lazy = lazy(preload);
  const Wrapped = ((props: object) => {
    const Loaded = loaded;
    return Loaded ? <Loaded {...props} /> : <Lazy {...props} />;
  }) as LazyPage;
  Wrapped.preload = preload;
  return Wrapped;
}

/** Downloads every page's chunk when the browser is idle, unless the user asked to save data. */
export function preloadWhenIdle(pages: LazyPage[]): () => void {
  const conn = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  if (conn?.saveData) return () => {};
  const run = () => { for (const p of pages) p.preload().catch(() => {}); };
  if ("requestIdleCallback" in window) {
    const id = window.requestIdleCallback(run, { timeout: 3000 });
    return () => window.cancelIdleCallback(id);
  }
  const t = setTimeout(run, 1500);
  return () => clearTimeout(t);
}
