import { useState } from "react";
import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { Kicker } from "@/components/Kicker";
import { AppShell } from "@/components/AppShell";
import { Stat } from "@/components/Stat";
import { buttonVariants } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import { QUERY_ORIGIN, QUERY_URL, type Cell } from "@/lib/live";
import { Footer } from "@/pages/landing/sections/Footer";
import { AskTheGraph } from "./AskTheGraph";
import { LivePanel } from "./LivePanel";
import { WhatIfCut } from "./WhatIfCut";
import { BarList, MiniTable, RouteMatrix } from "./marks";
import {
  asObjects, flowsFallback, FLOWS_CYPHER, MATRIX_CYPHER, matrixFallback, named, OVERVIEW_CYPHER, overviewFallback, pickers,
} from "./panels";

const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);
const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));

function Select({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: { key: string; name: string }[];
}) {
  return (
    <label className="flex flex-wrap items-center gap-2 text-body-s text-ink-3">
      {label}
      <select
        value={value} onChange={(e) => onChange(e.target.value)}
        className="h-8 max-w-full min-w-0 rounded-md border border-line-strong bg-raised px-2 text-body-s text-snow hover:border-line-hover"
      >
        {options.map((o) => <option key={o.key} value={o.key}>{o.name}</option>)}
      </select>
    </label>
  );
}

/** A named catalog query as a panel. Renders nothing when the catalog lacks the query. */
function NamedPanel({ name, title, params, controls, className, render }: {
  name: string; title: string; params?: Record<string, string>; controls?: React.ReactNode; className?: string;
  render: (rows: Record<string, Cell>[], columns: string[], raw: Cell[][]) => React.ReactNode;
}) {
  const { data } = useSite();
  const q = named(data, name);
  if (!q) return null;
  const p = params ?? q.params;
  // The committed answer only matches the catalog's own parameters.
  const same = JSON.stringify(p) === JSON.stringify(q.params);
  return (
    <LivePanel title={title} question={q.question} cypher={q.cypher} params={p} fallback={same ? q.fallback : null} controls={controls} className={className}>
      {(r) => render(asObjects(r.columns, r.rows), r.columns, r.rows)}
    </LivePanel>
  );
}

export default function DashboardPage() {
  const { data } = useSite();
  const { footholds, jewels } = pickers(data);
  const [foothold, setFoothold] = useState(footholds.find((f) => f.key === "github:anyone")?.key ?? footholds[0]?.key ?? "");
  const [jewel, setJewel] = useState(jewels[0]?.key ?? "");
  const mcp = `{
  "mcpServers": {
    "foothold-acme": { "type": "http", "url": "${QUERY_ORIGIN}/mcp" }
  }
}`;

  return (
    <AppShell title="Live dashboard">
      <div className="mx-auto max-w-7xl space-y-10 px-6 py-14 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Live dashboard" />
          <h1 className="font-display text-display-m text-snow md:text-display-l">The Acme graph, queried live.</h1>
          <p className="text-body-l text-ink-2">
            Every panel sends one Cypher query to a read-only copy of the Acme scan store, served by Relate on Render, when you
            open this page. Nothing here is a screenshot: open <span className="text-snow">Show the Cypher</span> on any panel to
            see the query, or press the refresh button to run it again.
          </p>
          <p className="font-mono text-code text-ink-3 wrap-anywhere">POST {QUERY_URL}</p>
        </header>

        <AskTheGraph />

        <LivePanel
          title="The store at a glance" question="How big is the graph, and what did the scan find?"
          cypher={OVERVIEW_CYPHER} fallback={overviewFallback(data)}
        >
          {(r) => {
            const o = asObjects(r.columns, r.rows)[0] ?? {};
            const tiles: [string, Cell | undefined][] = [
              ["Nodes in the store", o.nodes], ["Relationships", o.relationships], ["Routes to production data", o.routes],
              ["Reachable", o.reachable], ["Unknown", o.unknown], ["Fixes tested on a copy", o.fixes_tested],
              ["Fixes accepted", o.fixes_accepted], ["Intended flows", o.flows], ["File and line facts", o.evidence],
            ];
            return (
              <div className="grid grid-cols-2 gap-6 py-2 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-9">
                {tiles.map(([label, v]) => (
                  <Stat
                    key={label} value={v === null || v === undefined ? "–" : num(v)} label={label}
                    tone={label === "Routes to production data" || label === "Reachable" ? "rope" : "snow"}
                  />
                ))}
              </div>
            );
          }}
        </LivePanel>

        <LivePanel
          title="Who reaches which crown jewel" question="Every route from a foothold to production data. Select a cell to walk the route."
          cypher={MATRIX_CYPHER} fallback={matrixFallback(data)}
        >
          {(r) => (
            <RouteMatrix
              rows={asObjects(r.columns, r.rows).map((o) => ({
                foothold: str(o.foothold), jewel: str(o.crown_jewel), verdict: str(o.verdict), id: str(o.id), hops: num(o.hops),
              }))}
            />
          )}
        </LivePanel>

        <NamedPanel
          name="exposure" title="Exposure by foothold"
          render={(_, columns, raw) => (
            <MiniTable
              columns={columns.filter((c) => c !== "key")}
              rows={raw.map((r) => r.filter((_, i) => columns[i] !== "key"))}
              labels={{ foothold: "Foothold", crown_jewels: "Crown jewels", paths: "Paths", reachable: "Reachable", shortest_hops: "Shortest", routes: "Routes", with_tested_fix: "With a tested fix", accepted_risk: "Accepted risk" }}
            />
          )}
        />

        <WhatIfCut />

        <div className="grid gap-6 lg:grid-cols-2">
          <NamedPanel
            name="choke-points" title="Choke points"
            render={(rows) => (
              <BarList unit="routes" bars={rows.slice(0, 8).map((o) => ({ label: str(o.node), sub: str(o.kind), value: num(o.routes), href: `/explore?node=${encodeURIComponent(str(o.key))}` }))} />
            )}
          />
          <NamedPanel
            name="choke-edges" title="Single facts that carry the most routes"
            render={(rows) => (
              <BarList unit="routes" bars={rows.slice(0, 8).map((o) => ({ label: `${str(o.src)} → ${str(o.dst)}`, sub: str(o.type).toLowerCase().replaceAll("_", " "), value: num(o.routes) }))} />
            )}
          />
          <NamedPanel
            name="fix-coverage" title="Tested fixes, by routes closed"
            render={(rows) => (
              <BarList unit="routes closed" bars={rows.slice(0, 8).map((o) => ({ label: str(o.fix), value: num(o.paths_closed), title: `${str(o.fix)}: closes ${str(o.findings)}` }))} />
            )}
          />
          <NamedPanel
            name="fixes-that-break" title="Fixes rejected because they break the business"
            render={(_, columns, raw) => <MiniTable columns={columns} rows={raw} labels={{ fix: "Fix", closes: "Would close", breaks: "But breaks" }} limit={6} />}
          />
          <NamedPanel
            name="blast-radius" title="Blast radius" params={{ key: foothold }}
            controls={<Select label="If this is compromised:" value={foothold} onChange={setFoothold} options={footholds} />}
            render={(rows) => (
              <MiniTable
                columns={["reaches", "kind", "hops"]} labels={{ reaches: "Reaches" }} limit={11}
                rows={[...rows].sort((a, b) => Number(b.crown_jewel === "yes") - Number(a.crown_jewel === "yes") || num(a.hops) - num(b.hops))
                  .map((o) => [o.crown_jewel === "yes" ? `${str(o.node)} (crown jewel)` : str(o.node), str(o.kind), num(o.hops)])}
              />
            )}
          />
          <NamedPanel
            name="who-can-reach" title="Who can reach a crown jewel" params={{ jewel }}
            controls={<Select label="Crown jewel:" value={jewel} onChange={setJewel} options={jewels} />}
            render={(rows) => (
              <BarList unit="routes" bars={rows.slice(0, 10).map((o) => ({ label: str(o.node), sub: `${str(o.kind)}, ${num(o.hops)} hops`, value: num(o.routes) }))} />
            )}
          />
          <LivePanel
            title="Intended flows" question="Access the business needs. A fix that breaks one is rejected."
            cypher={FLOWS_CYPHER} fallback={flowsFallback(data)}
          >
            {(r) => <MiniTable columns={r.columns} rows={r.rows} labels={{ fixes_that_break_it: "Fixes that break it" }} />}
          </LivePanel>
          <NamedPanel
            name="technique-exposure" title="Escalation techniques on routes"
            render={(_, columns, raw) => <MiniTable columns={columns} rows={raw} labels={{ name: "Permissions", findings: "Routes", principals: "Who can use it" }} />}
          />
          <NamedPanel
            name="evidence-hotspots" title="Files behind the most routes"
            render={(rows) => <BarList unit="routes" bars={rows.slice(0, 8).map((o) => ({ label: str(o.file), value: num(o.findings) }))} />}
          />
          <NamedPanel
            name="undecided-hops" title="Hops the scan could not decide"
            render={(_, columns, raw) => <MiniTable columns={columns} rows={raw} labels={{ why: "Why unknown" }} />}
          />
        </div>

        <section aria-labelledby="yours" className="grid gap-6 lg:grid-cols-2">
          <div className="surface space-y-3 rounded-lg p-5">
            <h2 id="yours" className="text-heading-m text-snow">Run your own query</h2>
            <p className="text-body-s text-ink-3">
              Type any read-only Cypher against the same store. Writes fail, and a statement gets at most 10 seconds and 12 hops.
            </p>
            <div className="flex flex-wrap gap-2">
              <Link href="/console" className={buttonVariants()}>Open the Cypher console</Link>
              <Link href="/queries" className={buttonVariants({ variant: "outline" })}>Browse the named queries</Link>
            </div>
          </div>
          <div className="surface space-y-3 rounded-lg p-5">
            <h2 className="text-heading-m text-snow">Ask it from an AI agent</h2>
            <p className="text-body-s text-ink-3">The same store is an MCP server. Add this to an MCP client, such as Claude Code's .mcp.json, and ask about the Acme routes.</p>
            <CodeBlock code={mcp} lang="json" />
          </div>
        </section>
      </div>
      <Footer />
    </AppShell>
  );
}
