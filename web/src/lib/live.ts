// Live Cypher against the hosted, read-only copy of stores/acme.rl (relate serve behind Caddy, deploy/query).
// The endpoint also sits in the build's Content-Security-Policy (vite.config.ts) and in render.yaml.

export const QUERY_ORIGIN = "https://foothold-query.onrender.com";
export const QUERY_URL = `${QUERY_ORIGIN}/db/neo4j/query/v2`;
/** Where the app sends statements: the endpoint itself, or the dev server's proxy to it (vite.config.ts). */
const FETCH_URL = import.meta.env.DEV ? "/live/db/neo4j/query/v2" : QUERY_URL;

export type Cell = string | number | boolean | null | Cell[];
export interface LiveResult { columns: string[]; rows: Cell[][]; ms: number | null }

export class LiveError extends Error {
  readonly code: string | null;
  constructor(message: string, code: string | null = null) {
    super(message);
    this.code = code;
  }
}

/** One read-only statement on the hosted store. Throws LiveError on a network failure, a timeout or a Cypher error. */
export async function runCypher(
  statement: string,
  parameters: Record<string, unknown> = {},
  { timeoutMs = 20000, url = FETCH_URL, signal }: { timeoutMs?: number; url?: string; signal?: AbortSignal } = {},
): Promise<LiveResult> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  signal?.addEventListener("abort", () => ctl.abort(), { once: true });
  let res: Response;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ statement, parameters }),
      signal: ctl.signal,
    });
  } catch {
    throw new LiveError(ctl.signal.aborted ? "The query endpoint did not answer in time." : "The query endpoint is not reachable.");
  } finally {
    clearTimeout(timer);
  }
  const body = (await res.json().catch(() => null)) as
    | { data?: { fields: string[]; values: Cell[][] }; errors?: { code?: string; message?: string }[]; timings?: { elapsed_ms?: number } }
    | null;
  if (res.status === 502 || res.status === 503) {
    // A statement that runs out of memory restarts the store's server, which takes about a second; requests in
    // flight get 502 from the proxy.
    throw new LiveError("The query server restarted after a heavy statement. Run it again in a second.", String(res.status));
  }
  if (!res.ok || !body?.data) {
    const e = body?.errors?.[0];
    throw new LiveError(e?.message ?? `The query endpoint answered ${res.status}.`, e?.code ?? null);
  }
  return { columns: body.data.fields, rows: body.data.values, ms: body.timings?.elapsed_ms ?? null };
}

/** "0.4 ms", "12 ms", "1.3 s": the server's own time for a statement. */
export function formatMs(ms: number): string {
  if (ms < 1) return `${ms.toFixed(2)} ms`;
  if (ms < 10) return `${ms.toFixed(1)} ms`;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

/** A cell as display text: lists joined with commas. */
export const cellText = (c: Cell): string => (Array.isArray(c) ? c.map(cellText).join(", ") : c === null ? "" : String(c));
