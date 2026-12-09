import { useCallback, useEffect, useRef, useState } from "react";
import { LiveError, runCypher, type Cell, type Database, type LiveResult } from "./live";

export type LiveState =
  | { status: "loading"; result: LiveResult | null }
  | { status: "live"; result: LiveResult }
  /** The endpoint failed: the committed scan's own answer is shown instead, when there is one. */
  | { status: "offline"; result: LiveResult | null; error: string };

/**
 * Run one Cypher statement on the hosted store when the parameters change. `fallback` is the same query's answer
 * from the committed scan (acme.json), shown while loading and when the endpoint is down, so a panel is never empty.
 */
export function useLiveQuery(
  statement: string, params: Record<string, unknown>, fallback: { columns: string[]; rows: Cell[][] } | null, db: Database = "acme",
) {
  const key = JSON.stringify(params);
  const fb = useRef(fallback);
  fb.current = fallback;
  const [state, setState] = useState<LiveState>({ status: "loading", result: fallback ? { ...fallback, ms: null } : null });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const ctl = new AbortController();
    const prior = fb.current ? { ...fb.current, ms: null } : null;
    setState((s) => ({ status: "loading", result: s.result ?? prior }));
    runCypher(statement, JSON.parse(key) as Record<string, unknown>, { signal: ctl.signal, db })
      .then((result) => !ctl.signal.aborted && setState({ status: "live", result }))
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return;
        setState({ status: "offline", result: prior, error: e instanceof LiveError ? e.message : String(e) });
      });
    return () => ctl.abort();
  }, [statement, key, nonce, db]);

  const rerun = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, rerun };
}
