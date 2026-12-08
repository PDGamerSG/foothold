import { useMemo, useState } from "react";
import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import { Button } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import { formatMs, type Cell } from "@/lib/live";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { SourceChip } from "./LivePanel";
import { asObjects, named } from "./panels";

/** The relationship types a route walks, taken from the catalog's own route query so the two cannot drift. */
export function routeTypes(cypher: string): string {
  const m = cypher.match(/-\[:([A-Z_|]+)\]->/);
  return m ? m[1] : "HOLDS|AUTHENTICATES_AS|CAN_RUN_CODE_IN|RUNS_ON|ASSUMES_VIA_OIDC|CAN_ASSUME|CAN_ESCALATE_TO|ALLOWED|CAN_INSTRUCT|RUNS_IN|CONNECTS_TO";
}

export const cutCypher = (types: string) => `MATCH p = ACYCLIC (s:Identity {foothold: true})
  -[:${types}]->{1,12}
  (t:Resource {crown_jewel: true})
WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable' OR r.id IN $cut)
RETURN s.name AS foothold, t.name AS crown_jewel, count(DISTINCT p) AS routes
ORDER BY routes DESC, foothold, crown_jewel`;

const num = (c: Cell | undefined) => (typeof c === "number" ? c : Number(c ?? 0) || 0);

/**
 * Pick facts (relationships) to cut and let Relate count what is left. The cut is a filter inside the route
 * pattern on the read-only store, so nothing is deleted; a real fix is still proven by editing the inputs.
 */
export function WhatIfCut() {
  const { data } = useSite();
  const choke = named(data, "choke-edges");
  const types = routeTypes(named(data, "choke-points")?.cypher ?? "");
  const cypher = useMemo(() => cutCypher(types), [types]);
  const edges = useLiveQuery(choke?.cypher ?? "RETURN 1", {}, choke?.fallback ?? null);
  const options = useMemo(
    () => (edges.result ? asObjects(edges.result.columns, edges.result.rows) : [])
      .filter((o) => o.edge)
      .slice(0, 10)
      .map((o) => ({ id: String(o.edge), label: `${String(o.src)} → ${String(o.dst)}`, type: String(o.type).toLowerCase().replaceAll("_", " "), routes: num(o.routes) })),
    [edges.result],
  );
  const [cut, setCut] = useState<string[]>([]);
  const base = useLiveQuery(cypher, { cut: [] }, null);
  const after = useLiveQuery(cypher, { cut }, null);
  const [show, setShow] = useState(false);

  const sum = (r: typeof base.result) => (r ? asObjects(r.columns, r.rows).reduce((s, o) => s + num(o.routes), 0) : null);
  const pairs = (r: typeof base.result) => (r ? asObjects(r.columns, r.rows) : []);
  const before = pairs(base.result);
  const left = pairs(after.result);
  const leftKey = new Set(left.map((o) => `${o.foothold}|${o.crown_jewel}`));
  const closed = before.filter((o) => !leftKey.has(`${o.foothold}|${o.crown_jewel}`));
  const toggle = (id: string) => setCut((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  const offline = base.status === "offline" || after.status === "offline";

  return (
    <section className="surface rounded-lg" aria-labelledby="whatif">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="space-y-0.5">
          <h3 id="whatif" className="text-heading-s text-snow">What if you cut a fact?</h3>
          <p className="text-body-s text-ink-3">Pick relationships to cut. Relate recounts every route from a foothold to a crown jewel without them.</p>
        </div>
        <SourceChip state={after} />
      </header>
      <div className="grid gap-6 p-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-2">
          <p className="label text-ink-3">The facts that carry the most routes</p>
          <ul className="space-y-1.5">
            {options.map((o) => {
              const on = cut.includes(o.id);
              return (
                <li key={o.id}>
                  <button
                    type="button" aria-pressed={on} onClick={() => toggle(o.id)}
                    className={cn("flex w-full items-center justify-between gap-3 rounded-md border px-3 py-2 text-left transition-colors",
                      on ? "border-rope/50 bg-rope-tint/50" : "border-line hover:border-line-hover")}
                  >
                    <span className="min-w-0">
                      <span className={cn("block truncate text-body-s", on ? "text-snow line-through decoration-rope" : "text-ink-2")}>{o.label}</span>
                      <span className="label text-ink-3">{o.type} · on {o.routes} routes</span>
                    </span>
                    <span className={cn("label shrink-0", on ? "text-rope" : "text-ink-3")}>{on ? "Cut" : "Cut it"}</span>
                  </button>
                </li>
              );
            })}
          </ul>
          {cut.length > 0 && <Button variant="ghost" size="sm" onClick={() => setCut([])}>Clear the cuts</Button>}
        </div>
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="font-display text-stat text-snow tabular-nums">{sum(base.result) ?? "–"} <span className="text-ink-3">→</span> <span className={cn(cut.length && "text-lichen")}>{sum(after.result) ?? "–"}</span></p>
              <p className="mt-1 text-body-s text-ink-3">Routes to production data</p>
            </div>
            <div>
              <p className="font-display text-stat text-snow tabular-nums">{before.length || "–"} <span className="text-ink-3">→</span> <span className={cn(cut.length && "text-lichen")}>{after.result ? left.length : "–"}</span></p>
              <p className="mt-1 text-body-s text-ink-3">Foothold and crown jewel pairs still connected</p>
            </div>
          </div>
          {offline && <p className="text-body-s text-chalk">The hosted store did not answer, so this panel cannot count routes right now.</p>}
          {cut.length > 0 && after.result && (
            <div className="space-y-2">
              <p className="label text-ink-3">{closed.length ? `Cut off by this cut (${closed.length})` : "No foothold is cut off yet: other routes remain"}</p>
              <ul className="flex flex-wrap gap-1.5">
                {closed.map((o) => <li key={`${o.foothold}|${o.crown_jewel}`}><VerdictChip verdict="fixed">{`${o.foothold} ⇢ ${o.crown_jewel}`}</VerdictChip></li>)}
              </ul>
              <p className="label text-ink-3">Still connected</p>
              <ul className="space-y-1">
                {left.slice(0, 8).map((o) => (
                  <li key={`${o.foothold}|${o.crown_jewel}`} className="flex justify-between gap-3 text-body-s">
                    <span className="min-w-0 truncate text-ink-2">{String(o.foothold)} <span className="text-ink-4">⇢</span> {String(o.crown_jewel)}</span>
                    <span className="shrink-0 tabular-nums text-snow">{num(o.routes)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-body-s text-ink-3">
            Nothing is deleted: the cut is a filter inside the route pattern, run on the read-only store
            {after.status === "live" && after.result.ms !== null ? ` in ${formatMs(after.result.ms)}` : ""}. A cut is not a fix: Foothold
            proves a fix by editing a copy of the configuration and scanning again, because an edit can change more or less than one
            relationship (<code className="font-mono text-code">foothold rehearse</code> shows where the two differ). See it on <Link href="/try" className="text-snow underline decoration-line-hover underline-offset-4">Try a pull request</Link>.
          </p>
          <button type="button" onClick={() => setShow((s) => !s)} className="label text-ink-3 hover:text-snow">{show ? "Hide the Cypher" : "Show the Cypher"}</button>
          {show && <CodeBlock code={`:param cut => ${JSON.stringify(cut)}\n${cypher}`} lang="cypher" />}
        </div>
      </div>
    </section>
  );
}
