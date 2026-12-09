import { ArrowDownIcon, ArrowRightIcon } from "lucide-react";
import { Link } from "wouter";
import { VerdictChip } from "@/components/VerdictChip";
import { AGENT_CHAIN_CYPHER, AGENT_CHAIN_RECORDED, AGENT_ROUTES_CYPHER, agentChains, agentRoutesFallback, type AgentChain } from "@/lib/agents";
import { useSite } from "@/lib/DataProvider";
import type { Cell } from "@/lib/live";
import { cn } from "@/lib/utils";
import { LivePanel } from "@/pages/dashboard/LivePanel";

const WHERE: Record<string, string> = { local: "on a developer's laptop", ci: "in a GitHub Actions job" };

function Step({ kind, children, tone = "plain" }: { kind: string; children: React.ReactNode; tone?: "plain" | "agent" | "risk" }) {
  return (
    <div className={cn("min-w-0 rounded-md border px-3 py-2", tone === "agent" ? "border-rope/40 bg-rope-tint/30" : tone === "risk" ? "border-chalk/40 bg-chalk-tint/30" : "border-line bg-raised")}>
      <p className="label text-ink-3">{kind}</p>
      <div className="text-body-s text-snow">{children}</div>
    </div>
  );
}

const Arrow = () => (
  <span aria-hidden className="flex justify-center text-ink-3 md:items-center">
    <ArrowDownIcon className="size-4 md:hidden" /><ArrowRightIcon className="hidden size-4 md:block" />
  </span>
);

/** One agent as a chain: who drives it, the agent, what it starts or runs in, and what that holds. */
function ChainCard({ c }: { c: AgentChain }) {
  const drivers = [
    ...c.runBy.map((name) => ({ name, how: "runs it", verdict: "reachable", via: "" })),
    ...c.instructedBy.map((i) => ({ name: i.name, how: "can instruct it", verdict: i.verdict, via: i.via })),
  ];
  return (
    <li className="space-y-3 rounded-lg border border-line p-3 md:p-4">
      <div className="grid gap-2 md:grid-cols-[minmax(0,1fr)_1.25rem_minmax(0,1fr)_1.25rem_minmax(0,1.2fr)_1.25rem_minmax(0,1fr)] md:items-stretch">
        <Step kind="Who controls it" tone={drivers.some((d) => d.verdict === "unknown") ? "risk" : "plain"}>
          {drivers.length ? drivers.map((d) => (
            <p key={d.name + d.how}>{d.name} <span className="text-ink-3">{d.how}{d.verdict === "unknown" && " (unknown)"}</span></p>
          )) : <span className="text-ink-3">Nobody recorded</span>}
        </Step>
        <Arrow />
        <Step kind="Agent" tone="agent">
          <p>{c.agent}</p>
          <p className="text-ink-3">{c.product}, {WHERE[c.runsOn] ?? c.runsOn}</p>
        </Step>
        <Arrow />
        <Step kind={c.servers.length ? "MCP server it starts" : "CI job it runs in"}>
          {c.servers.map((s) => (
            <div key={s.name}>
              <p>{s.name}</p>
              <p className="font-mono text-code break-all text-ink-3">{s.command}</p>
            </div>
          ))}
          {c.jobs.map((j) => <p key={j}>{j}</p>)}
          {!c.servers.length && !c.jobs.length && <span className="text-ink-3">None</span>}
        </Step>
        <Arrow />
        <Step kind={c.servers.length ? "Credential that server holds" : "AWS role that job signs in as"}>
          {c.credentials.map((k) => <div key={k.key}><p>{k.key}</p><p className="text-ink-3">{k.scope}</p></div>)}
          {c.jobRoles.map((r) => <p key={r}>{r}</p>)}
          {!c.credentials.length && !c.jobRoles.length && <span className="text-ink-3">None</span>}
        </Step>
      </div>
      <ul className="space-y-1 text-body-s text-ink-3">
        {c.instructedBy.filter((i) => i.via).map((i) => (
          <li key={i.name}>
            Why {i.name.toLowerCase().startsWith("any ") ? i.name.charAt(0).toLowerCase() + i.name.slice(1) : i.name} can instruct it: {i.via}.
            {i.verdict === "unknown" && " Whether the agent obeys text someone else wrote cannot be read from files, so this hop is unknown, not reachable."}
          </li>
        ))}
        {c.serverCodeFrom.map((s) => (
          <li key={s.name}>
            {s.name} can run code in {c.servers.length === 1 ? "this server" : "these servers"}{s.via && `: ${s.via}`}.
            {s.via.startsWith("unpinned") && " The command names no exact version, so the next release the maintainer publishes is what runs."}
          </li>
        ))}
        <li>Declared in <span className="font-mono text-code text-ink-2">{c.evidence}</span>{c.servers.map((s) => <span key={s.name}>; server in <span className="font-mono text-code text-ink-2">{s.file}</span></span>)}.</li>
      </ul>
    </li>
  );
}

const str = (c: Cell | undefined) => (c === null || c === undefined ? "" : String(c));

export function AgentGraph() {
  const { data } = useSite();
  return (
    <div className="space-y-6">
      <LivePanel
        title="Who controls each agent, and what it can touch" cypher={AGENT_CHAIN_CYPHER} fallback={AGENT_CHAIN_RECORDED}
        question="For every agent: who runs it or can instruct it, the MCP server it starts and the credential that server holds, or the CI job it runs in."
      >
        {(r) => {
          const chains = agentChains(r);
          return chains.length
            ? <ul className="space-y-3">{chains.map((c) => <ChainCard key={c.agent} c={c} />)}</ul>
            : <p className="text-body-s text-ink-3">The scan found no agents.</p>;
        }}
      </LivePanel>

      <LivePanel
        title="Routes that pass through an agent" cypher={AGENT_ROUTES_CYPHER} fallback={agentRoutesFallback(data)}
        question="Every route from a foothold to a crown jewel with a step through an agent or an MCP server. Open one to walk it hop by hop."
      >
        {(r) => {
          const col = (name: string) => r.columns.indexOf(name);
          if (!r.rows.length) return <p className="text-body-s text-ink-3">No route passes through an agent.</p>;
          return (
            <ul className="space-y-2">
              {r.rows.map((row) => {
                const id = str(row[col("id")]), verdict = str(row[col("verdict")]);
                const route = (row[col("route")] as Cell[] | null ?? []).map(str);
                const through = new Set((row[col("through")] as Cell[] | null ?? []).map(str));
                return (
                  <li key={id}>
                    <Link href={`/explore?route=${encodeURIComponent(id)}`} className="block space-y-1.5 rounded-md border border-line p-3 transition-colors hover:border-line-hover hover:bg-snow/[0.03]">
                      <span className="flex flex-wrap items-center gap-2">
                        <VerdictChip verdict={verdict === "unknown" ? "unknown" : "reachable"}>{verdict}</VerdictChip>
                        <span className="font-mono text-code text-ink-3">{id}</span>
                        <span className="text-body-s text-ink-3">{str(row[col("hops")])} hops to {str(row[col("crown_jewel")])}</span>
                        {row[col("model_dependent")] === true && <span className="text-body-s text-chalk">depends on the agent obeying injected text</span>}
                        <span className="ml-auto inline-flex items-center gap-1 text-body-s text-ink-2">Walk it<ArrowRightIcon aria-hidden className="size-3.5" /></span>
                      </span>
                      <span className="block text-body-s wrap-anywhere text-ink-2">
                        {route.map((n, i) => (
                          <span key={`${n}-${i}`}>
                            {i > 0 && <span aria-hidden className="text-ink-3"> → </span>}
                            <span className={cn(through.has(n) ? "rounded-xs bg-rope-tint px-1 text-rope" : i === 0 || i === route.length - 1 ? "text-snow" : undefined)}>{n}</span>
                          </span>
                        ))}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          );
        }}
      </LivePanel>
    </div>
  );
}
