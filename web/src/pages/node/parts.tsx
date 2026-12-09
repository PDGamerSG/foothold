import { useEffect, useState, type ReactNode } from "react";
import { useLocation, useSearch } from "wouter";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Cell, Database, LiveResult } from "@/lib/live";
import { graphPhrase, isDatabase, kindOf } from "@/lib/node";
import { loadRepoIndex } from "@/lib/repos";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { setWorkspace, useWorkspace } from "@/lib/workspace";
import { StatePanel } from "./StatePanel";

/** The node's kind as a small tag. */
export function KindChip({ label, className }: { label: string; className?: string }) {
  return (
    <span title={kindOf(label).what} className={cn("label inline-flex shrink-0 items-center rounded-xs bg-lift px-1.5 py-[3px] text-ink-2", className)}>
      {kindOf(label).title}
    </span>
  );
}

/** Placeholder lines while the first answer is on its way. */
export function Waiting({ lines = 3 }: { lines?: number }) {
  return (
    <div className="space-y-2.5" role="status" aria-label="Waiting for the live graph">
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} className={cn("h-4 bg-lift", i % 2 ? "w-2/3" : "w-full")} />)}
    </div>
  );
}

/** Said when the store did not answer and no saved copy of that graph exists. */
export function Unreachable({ db, error, rerun }: { db: Database; error: string; rerun: () => void }) {
  return (
    <div className="space-y-3">
      <p className="text-body-m text-ink-2">
        The live graph did not answer. {error} There is no saved copy of {graphPhrase(db)} to show instead.
      </p>
      <Button variant="outline" size="sm" onClick={rerun}>Ask again</Button>
    </div>
  );
}

/** Shown over an answer rebuilt from the committed Acme scan while the store is down. */
export function SavedCopyNote() {
  return (
    <p className="mb-3 rounded-md bg-chalk-tint px-3 py-2 text-body-s text-chalk">
      The live graph did not answer, so this is the saved copy of the Acme scan. It keeps the attack graph and the routes,
      not every record, so some counts are lower than live.
    </p>
  );
}

/**
 * One panel, one live Cypher statement, as LivePanel: a question, the answer, where it came from, and the Cypher.
 * Unlike LivePanel it says plainly when the store is down and there is nothing saved to show.
 */
export function QueryPanel({ id, title, question, cypher, params = {}, fallback, db, controls, className, children }: {
  id?: string; title: string; question: string; cypher: string; params?: Record<string, unknown>; db: Database;
  fallback: { columns: string[]; rows: Cell[][] } | null; controls?: ReactNode; className?: string;
  children: (result: LiveResult) => ReactNode;
}) {
  const state = useLiveQuery(cypher, params, fallback, db);
  return (
    <StatePanel id={id} title={title} question={question} cypher={cypher} params={params} state={state} rerun={state.rerun} controls={controls} className={className}>
      {state.result ? (
        <>
          {state.status === "offline" && <SavedCopyNote />}
          {children(state.result)}
        </>
      ) : state.status === "offline" ? <Unreachable db={db} error={state.error} rerun={state.rerun} /> : <Waiting />}
    </StatePanel>
  );
}

/**
 * Which store the page reads: `?db=` in the address wins and becomes the reader's choice; the graph switch then
 * keeps the address in step, so a copied link opens the same graph.
 */
export function useNodeDb(): Database {
  const search = useSearch();
  const fromUrl = new URLSearchParams(search).get("db");
  const urlDb = isDatabase(fromUrl) ? fromUrl : null;
  const [db] = useWorkspace();
  const [, navigate] = useLocation();
  const [prev, setPrev] = useState(db);

  useEffect(() => {
    if (urlDb) setWorkspace(urlDb);
  }, [urlDb]);

  useEffect(() => {
    if (prev === db) return;
    setPrev(db);
    const q = new URLSearchParams(window.location.search);
    if (q.get("db") && q.get("db") !== db) {
      q.set("db", db);
      navigate(`${window.location.pathname}?${q}`, { replace: true });
    }
  }, [db, prev, navigate]);

  return urlDb ?? db;
}

/** Repository → scanned commit, for links to the exact line on GitHub. Empty for the Acme example. */
export function useRepoShas(db: Database): Map<string, string> {
  const [shas, setShas] = useState<Map<string, string>>(new Map());
  useEffect(() => {
    if (db !== "repos") return;
    let live = true;
    loadRepoIndex()
      .then((ix) => live && setShas(new Map(ix.repos.map((r) => [r.repo, r.sha]))))
      .catch(() => { /* no index: links fall back to the default branch */ });
    return () => { live = false; };
  }, [db]);
  return shas;
}

export const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));
export const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);

/** Rows as objects keyed by column. */
export const asObjects = (r: { columns: string[]; rows: Cell[][] }): Record<string, Cell>[] =>
  r.rows.map((row) => Object.fromEntries(r.columns.map((c, i) => [c, row[i]])));
