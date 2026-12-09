import { useMemo } from "react";
import { useSessionState } from "@/lib/useSessionState";
import { Link } from "wouter";
import { ExportButton } from "@/components/ExportButton";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { useSite } from "@/lib/DataProvider";
import {
  ACME_QUEUE_CYPHER, acmeRoutesFromLive, acmeRoutesFromSite, describeFilter, filterRoutes, NO_FILTER, rankRoutes, routesMarkdown,
  type QueueFilter, type RankedRoute,
} from "@/lib/queue";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { WORKSPACES } from "@/lib/workspace";
import { layerName, plural } from "@/lib/words";
import { CELL, CypherToggle, EmptyState, FilterBar, QueuePanel, QueueTable, ROW, VerdictLegend } from "./parts";

const NO_PARAMS = {};

function FixCell({ r }: { r: RankedRoute }) {
  if (r.fix) {
    return (
      <div className="space-y-1">
        <Link href="/plan" className="line-clamp-2 text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow" title={r.fix.title}>
          {r.fix.title}
        </Link>
        <p className="label text-lichen">Closes {r.fix.closes} {plural(r.fix.closes, "route")}</p>
      </div>
    );
  }
  if (r.acceptedRisk) {
    return (
      <div className="space-y-1">
        <VerdictChip verdict="neutral">Accepted risk</VerdictChip>
        <p className="text-body-s text-ink-3">Left open on purpose, with a sign-off. <Link href="/plan" className="text-ink-2 underline underline-offset-4 hover:text-snow">See the plan</Link></p>
      </div>
    );
  }
  return <span className="text-ink-3">No tested fix yet</span>;
}

/** Every route in the Acme graph, ranked, live from the store with the committed scan as the fallback. */
export function AcmeQueue() {
  const { data } = useSite();
  const live = useLiveQuery(ACME_QUEUE_CYPHER, NO_PARAMS, null, "acme");
  const fromStore = live.result !== null;
  const ranked = useMemo(
    () => rankRoutes(live.result ? acmeRoutesFromLive(live.result.columns, live.result.rows) : acmeRoutesFromSite(data)),
    [live.result, data],
  );
  const [filter, setFilter] = useSessionState<QueueFilter>("queue.acme", NO_FILTER);
  const rows = filterRoutes(ranked, filter);

  // Layers every route crosses (its start and its end) do not narrow anything, so only the others are offered.
  const layers = [...new Set(ranked.flatMap((r) => r.layers))].filter((l) => !ranked.every((r) => r.layers.includes(l)));
  const count = (v: string) => ranked.filter((r) => r.verdict === v).length;
  const withFix = ranked.filter((r) => r.fix).length;

  const markdown = () => routesMarkdown(rows, {
    origin: window.location.origin, workspace: WORKSPACES.acme.label, date: new Date().toISOString().slice(0, 10), total: ranked.length,
    filters: describeFilter(filter, { level: "verdict", kind: "crosses" }),
    source: fromStore ? "the live Relate store" : "the committed scan (the store did not answer)",
  });

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-4">
        <Stat value={ranked.length} label="Open routes" tone="rope" />
        <Stat value={count("reachable")} label="Reachable" tone="rope" />
        <Stat value={count("unknown")} label="Unknown" />
        <Stat value={withFix} label="With an accepted fix" />
      </div>
      <QueuePanel
        title="Routes, worst first"
        sub="One row per route. Open a route to walk it hop by hop; open its fix to see the patch in the plan."
        state={live}
        actions={<ExportButton label="Markdown" filename="foothold-risk-queue.md" build={markdown} disabled={!rows.length} />}
        footer={<CypherToggle cypher={ACME_QUEUE_CYPHER} />}
      >
        <FilterBar
          filter={filter} onChange={setFilter} placeholder="Search footholds, crown jewels, techniques, fixes"
          level={{ label: "Verdict", options: [
            { value: "all", label: `All (${ranked.length})` },
            { value: "reachable", label: `Reachable (${count("reachable")})` },
            { value: "unknown", label: `Unknown (${count("unknown")})` },
          ] }}
          kind={{ label: "Crosses", options: [{ value: "all", label: "Any layer" }, ...layers.map((l) => ({ value: l, label: layerName(l) }))] }}
          shown={rows.length} total={ranked.length} noun="routes"
        />
        <VerdictLegend unknown="At least one hop could not be decided, for example an agent that may or may not obey text someone plants. Check it by hand." />
        {rows.length === 0 ? (
          <EmptyState total={ranked.length} noun="routes" onClear={() => setFilter(NO_FILTER)} />
        ) : (
          <QueueTable
            minWidth="58rem"
            head={[
              { label: "Rank", className: "w-10" }, { label: "Verdict", className: "w-[5.5rem]" }, { label: "Foothold → crown jewel", className: "min-w-[14rem]" },
              { label: "Hops", className: "w-12 text-right" }, { label: "Layers crossed", className: "w-36" }, { label: "Technique", className: "w-44" },
              { label: "Best accepted fix", className: "min-w-[13rem]" },
            ]}
          >
            {rows.map((r) => (
              <tr key={r.id} className={ROW}>
                <td className={CELL}><span className="font-display text-heading-s text-ink-2 tabular-nums">{r.rank}</span></td>
                <td className={CELL}><VerdictChip verdict={r.verdict === "unknown" ? "unknown" : "reachable"}>{r.verdict}</VerdictChip></td>
                <td className={CELL}>
                  <Link href={`/explore?route=${encodeURIComponent(r.id)}`} className="group block rounded-sm" title={`Open ${r.id} in the explorer`}>
                    <span className="block text-body-m font-medium text-snow group-hover:underline group-hover:underline-offset-4">{r.foothold}</span>
                    <span className="block text-ink-2">→ {r.jewel} <span className="text-ink-3">({r.jewelRoutes} {plural(r.jewelRoutes, "route")} reach it)</span></span>
                    <span className="font-mono text-code text-ink-3">{r.id}</span>
                  </Link>
                </td>
                <td className={`${CELL} text-right font-display text-heading-s text-snow tabular-nums`}>{r.hops}</td>
                <td className={CELL}>
                  <span className="flex flex-wrap gap-1">
                    {r.layers.map((l) => <span key={l} className="label rounded-xs bg-lift px-1.5 py-[3px] text-ink-2">{layerName(l)}</span>)}
                  </span>
                </td>
                <td className={`${CELL} text-ink-2`}>{r.techniques.length ? r.techniques.join("; ") : <span className="text-ink-3">None named</span>}</td>
                <td className={CELL}><FixCell r={r} /></td>
              </tr>
            ))}
          </QueueTable>
        )}
      </QueuePanel>
    </div>
  );
}
