import { Link } from "wouter";
import { Stat } from "@/components/Stat";
import { buttonVariants } from "@/components/ui/button";
import type { Cell } from "@/lib/live";
import type { SiteData } from "@/lib/types";
import { LivePanel } from "@/pages/dashboard/LivePanel";
import { RouteMatrix } from "@/pages/dashboard/marks";
import { asObjects, MATRIX_CYPHER, matrixFallback, OVERVIEW_CYPHER, overviewFallback } from "@/pages/dashboard/panels";

const num = (c: Cell | undefined) => (typeof c === "number" ? c : Number(c ?? 0) || 0);

/** The live dashboard's two first panels on the home page: the store at a glance and who reaches what. */
export function LiveSection({ data }: { data: SiteData }) {
  return (
    <section data-beat="face" aria-labelledby="live-title" className="relative px-4 py-24 md:px-20">
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-canvas/80" />
      <div className="relative mx-auto max-w-6xl space-y-6">
        <div className="max-w-3xl space-y-3">
          <h2 id="live-title" className="font-display text-display-m text-snow md:text-display-l">Live from the graph.</h2>
          <p className="text-body-l text-ink-2">
            These panels query the hosted Relate store as this page loads. Open the dashboard for choke points, blast radius,
            a what-if cut and questions in plain words, or see the same scan on real repositories.
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            <Link href="/dashboard" className={buttonVariants({ size: "lg" })}>Open the live dashboard</Link>
            <Link href="/repos" className={buttonVariants({ variant: "outline", size: "lg" })}>Real repositories</Link>
            <Link href="/try" className={buttonVariants({ variant: "outline", size: "lg" })}>Try a pull request</Link>
          </div>
        </div>
        <LivePanel title="The store at a glance" question="How big is the graph, and what did the scan find?" cypher={OVERVIEW_CYPHER} fallback={overviewFallback(data)}>
          {(r) => {
            const o = asObjects(r.columns, r.rows)[0] ?? {};
            return (
              <div className="grid grid-cols-2 gap-6 py-2 sm:grid-cols-3 lg:grid-cols-6">
                <Stat value={num(o.nodes)} label="Nodes" />
                <Stat value={num(o.relationships)} label="Relationships" />
                <Stat value={num(o.routes)} label="Attack paths to production data" tone="rope" />
                <Stat value={num(o.reachable)} label="Reachable" tone="rope" />
                <Stat value={num(o.fixes_tested)} label="Fixes tested on a copy" />
                <Stat value={num(o.flows)} label="Intended flows kept" />
              </div>
            );
          }}
        </LivePanel>
        <LivePanel title="Who reaches which crown jewel" question="Every route from a foothold to production data. Select a cell to walk the route." cypher={MATRIX_CYPHER} fallback={matrixFallback(data)}>
          {(r) => (
            <RouteMatrix
              rows={asObjects(r.columns, r.rows).map((o) => ({
                foothold: String(o.foothold ?? ""), jewel: String(o.crown_jewel ?? ""), verdict: String(o.verdict ?? ""), id: String(o.id ?? ""), hops: num(o.hops),
              }))}
            />
          )}
        </LivePanel>
      </div>
    </section>
  );
}
