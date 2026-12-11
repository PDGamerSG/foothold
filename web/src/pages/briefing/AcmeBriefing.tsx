import { ArrowRightIcon } from "lucide-react";
import { useEffect, useMemo, type RefObject } from "react";
import { Link } from "wouter";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { buttonVariants } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import { acmeEvidenceUrl, today, type Brief, type BriefSection } from "@/lib/briefing";
import { DATABASES, QUERY_ORIGIN } from "@/lib/live";
import { plural } from "@/lib/words";
import { cn } from "@/lib/utils";
import {
  CHOKE_CYPHER, chokeFallback, chokeFrom, chokeItems, EXPOSURE_CYPHER, exposureFallback, exposureFrom, exposureItems,
  FIXES_CYPHER, fixesFallback, fixesFrom, fixItems, FLOWS_CYPHER, flowRejected, flowsFallback, flowsFrom, flowItems,
  footholdOutcome, HEADLINE_CYPHER, headlineFallback, headlineFollow, headlineFrom, headlineSentence, JEWELS_CYPHER,
  jewelsFallback, jewelsFrom, jewelItems, kindWord, readNextItems, routeLine, TOP_ROUTE_CYPHER, topRouteFallback, topRouteFrom,
} from "./acme";
import { BriefPanel, EvidenceLinks, RankList, useBriefQuery, type BriefQuery } from "./BriefPanel";
import { INTRO, Terms } from "./Terms";

export const ACME_TERMS: [string, string][] = [
  ["Foothold", "Where an attacker starts: a person, a machine or an outside party that could be taken over or turn against you, such as any GitHub user or a developer's laptop."],
  ["Crown jewel", "What must not leak: production data and the secrets that open it."],
  ["Route", "A chain of steps from a foothold to a crown jewel. Every step is backed by a line in a config file."],
  ["Hop", "One step on a route, such as \"runs code in this CI job\" or \"can take this cloud role\"."],
  ["Reachable or unknown", "The verdict on a route. Reachable: the files show every hop works. Unknown: at least one hop depends on something the scan could not see."],
  ["Choke point", "A step that many routes pass through. One fix there closes all of them."],
  ["Intended flow", "Access the business needs, such as the deploy job updating production. A fix must not break it."],
];

const LEADS = {
  head: "The whole graph in one sentence, counted live.",
  jewels: "For each crown jewel: how many routes reach it, and from which footholds.",
  exposure: "Where an attacker would start. The footholds that reach the most come first.",
  fixes: "The fix plan: tested changes picked greedily, the one that closes the most routes first, without breaking an intended flow. Do them in this order.",
  choke: "The steps most routes pass through. A fix at a choke point closes every route through it.",
  flows: "Access the business needs. A fix that breaks one is rejected, however many routes it closes.",
  next: "The one route to read first, then the pages that go deeper.",
};

const section = (title: string, lead: string, q: BriefQuery, rest: Omit<BriefSection, "title" | "lead" | "source" | "cypher" | "params">): BriefSection =>
  ({ title, lead, source: q.source, cypher: q.cypher, params: q.params, ...rest });

/** The Acme example's briefing: seven live panels. `briefRef` always holds what the panels show, for the download. */
export function AcmeBriefing({ briefRef }: { briefRef: RefObject<Brief | null> }) {
  const { data } = useSite();
  const fb = useMemo(() => ({
    head: headlineFallback(data), jewels: jewelsFallback(data), exposure: exposureFallback(data), fixes: fixesFallback(data),
    choke: chokeFallback(data), flows: flowsFallback(data), top: topRouteFallback(data),
  }), [data]);

  const qHead = useBriefQuery(HEADLINE_CYPHER, fb.head, "acme");
  const qJewels = useBriefQuery(JEWELS_CYPHER, fb.jewels, "acme");
  const qExposure = useBriefQuery(EXPOSURE_CYPHER, fb.exposure, "acme");
  const qFixes = useBriefQuery(FIXES_CYPHER, fb.fixes, "acme");
  const qChoke = useBriefQuery(CHOKE_CYPHER, fb.choke, "acme");
  const qFlows = useBriefQuery(FLOWS_CYPHER, fb.flows, "acme");
  const qTop = useBriefQuery(TOP_ROUTE_CYPHER, fb.top, "acme");

  const head = useMemo(() => headlineFrom(qHead.rows), [qHead.rows]);
  const jewels = useMemo(() => jewelsFrom(qJewels.rows), [qJewels.rows]);
  const exposure = useMemo(() => exposureFrom(qExposure.rows), [qExposure.rows]);
  const fixes = useMemo(() => fixesFrom(qFixes.rows), [qFixes.rows]);
  const choke = useMemo(() => chokeFrom(qChoke.rows), [qChoke.rows]);
  const flows = useMemo(() => flowsFrom(qFlows.rows), [qFlows.rows]);
  const top = useMemo(() => topRouteFrom(qTop.rows), [qTop.rows]);

  const sentence = head ? headlineSentence(head) : "Counting routes…";
  const follow = head ? headlineFollow(head) : "";
  const stats = head ? [
    { label: "Routes to a crown jewel", value: head.routes },
    { label: "Reachable now", value: head.reachable },
    { label: "Closed by the fix plan", value: head.closed },
  ] : [];
  const brokenByPlan = flows.filter((f) => f.brokenByPlan).length;

  const brief: Brief = {
    title: "Security briefing: Acme example",
    intro: INTRO,
    store: "Acme example (example data: a made-up company, every layer in one small graph)",
    date: today(),
    facts: [
      ["Scan", String(data.scan.scanned_at ?? data.scan.as_of ?? "unknown").slice(0, 10)],
      ["Queries", `POST ${QUERY_ORIGIN}${DATABASES.acme.path}`],
    ],
    headline: sentence, follow, stats, headlineSource: qHead.source, headlineCypher: qHead.cypher, terms: ACME_TERMS,
    origin: typeof window === "undefined" ? "" : window.location.origin,
    sections: [
      section("Crown jewels at risk", LEADS.jewels, qJewels, { items: jewelItems(jewels), empty: "No crown jewel is reached." }),
      section("Footholds that reach the most", LEADS.exposure, qExposure, { items: exposureItems(exposure), empty: "No foothold reaches a crown jewel." }),
      section("Fix these first", LEADS.fixes, qFixes, { items: fixItems(fixes), ordered: true, empty: "There is no fix plan in this graph.", more: { text: "Open the fix plan", href: "/plan" } }),
      section("Where routes converge", LEADS.choke, qChoke, { items: chokeItems(choke), empty: "No step is shared by two routes." }),
      section("What must keep working", LEADS.flows, qFlows, { items: flowItems(flows), empty: "No intended flows are declared." }),
      section("Read next", LEADS.next, qTop, { items: readNextItems(top) }),
    ],
  };
  // What the download writes: always the answers on screen now.
  useEffect(() => { briefRef.current = brief; });

  return (
    <div className="space-y-6">
      <Terms terms={ACME_TERMS} />

      <BriefPanel id="b-head" title="The short version" lead={LEADS.head} q={qHead}>
        <div className="space-y-5 py-1">
          <p className="max-w-4xl font-display text-heading-m text-snow md:text-display-m">{sentence}</p>
          {follow && <p className="max-w-3xl text-body-m text-ink-2">{follow}</p>}
          <div className="grid grid-cols-3 gap-4 border-t border-line pt-4">
            {stats.map((s, i) => <Stat key={s.label} value={s.value} label={s.label} tone={i < 2 ? "rope" : "snow"} />)}
          </div>
        </div>
      </BriefPanel>

      <div className="grid gap-6 lg:grid-cols-2">
        <BriefPanel id="b-jewels" title="Crown jewels at risk" lead={LEADS.jewels} q={qJewels}>
          <RankList
            unit="route" empty="No crown jewel is reached."
            rows={jewels.map((j) => ({
              key: j.key, label: j.name, href: `/node/${encodeURIComponent(j.key)}`, value: j.routes,
              sub: <>{j.reachable} reachable now, the shortest {j.shortest} {plural(j.shortest, "hop")}. From: {j.footholds.join(", ")}.</>,
            }))}
          />
        </BriefPanel>
        <BriefPanel id="b-exposure" title="Footholds that reach the most" lead={LEADS.exposure} q={qExposure}>
          <RankList
            unit="route" empty="No foothold reaches a crown jewel."
            rows={exposure.map((f) => ({
              key: f.key, label: f.name, href: `/node/${encodeURIComponent(f.key)}`, value: f.routes,
              sub: <>To {f.jewels.join(", ")}, the shortest {f.shortest} {plural(f.shortest, "hop")}. {footholdOutcome(f)}</>,
            }))}
          />
        </BriefPanel>
      </div>

      <BriefPanel id="b-fixes" title="Fix these first" lead={LEADS.fixes} q={qFixes} more={{ text: "Open the fix plan", href: "/plan" }}>
        {fixes.length ? (
          <ol className="divide-y divide-line">
            {fixes.map((x) => (
              <li key={x.candidate || x.step} className="grid grid-cols-[auto_minmax(0,1fr)] gap-3 py-3 first:pt-1 last:pb-1">
                <span className="grid size-6 place-items-center rounded-full bg-rope-tint font-display text-[0.875rem] leading-none text-rope tabular-nums ring-1 ring-rope/40 ring-inset">{x.step}</span>
                <div className="min-w-0 space-y-1">
                  <p className="text-body-m wrap-anywhere text-snow">{x.title}</p>
                  <p className="flex flex-wrap gap-x-3 gap-y-1 text-body-s text-ink-3">
                    <span>Closes <span className="font-display text-snow tabular-nums">{x.closed}</span> {plural(x.closed, "route")}</span>
                    <span className={x.broken ? "text-rope" : "text-lichen"}>Breaks {x.broken} intended {plural(x.broken, "flow")}</span>
                    <span>{x.lines} {plural(x.lines, "line")} changed</span>
                  </p>
                  <EvidenceLinks label="Edits" links={x.files.map((f) => ({ text: f, href: acmeEvidenceUrl(f) }))} />
                </div>
              </li>
            ))}
          </ol>
        ) : <p className="text-body-s text-ink-3">There is no fix plan in this graph.</p>}
      </BriefPanel>

      <div className="grid gap-6 lg:grid-cols-2">
        <BriefPanel id="b-choke" title="Where routes converge" lead={LEADS.choke} q={qChoke}>
          <RankList
            unit="route" empty="No step is shared by two routes."
            rows={choke.map((c) => ({
              key: c.key, label: c.name, href: `/node/${encodeURIComponent(c.key)}`, value: c.routes,
              sub: <>A {kindWord(c.kind)}. {c.routes} of {c.total} {plural(c.total, "route")} pass through it.</>,
            }))}
          />
        </BriefPanel>
        <BriefPanel id="b-flows" title="What must keep working" lead={LEADS.flows} q={qFlows}>
          {brokenByPlan === 0 && flows.length > 0 && (
            <p className="mb-3 text-body-s text-lichen">The fix plan breaks none of the {flows.length} intended flows.</p>
          )}
          <ul className="divide-y divide-line">
            {flows.map((f) => (
              <li key={f.id} className="min-w-0 py-2.5 first:pt-0 last:pb-0">
                <div className="flex items-start justify-between gap-3">
                  <p className="min-w-0 text-body-s text-snow">{f.description || f.id}</p>
                  <VerdictChip verdict={f.brokenByPlan ? "reachable" : f.verdict === "unknown" ? "unknown" : "fixed"} className="shrink-0">
                    {f.brokenByPlan ? "Broken" : f.verdict === "unknown" ? "Unknown" : "Keeps working"}
                  </VerdictChip>
                </div>
                {f.breakers > 0 && <p className="text-body-s text-ink-3">{flowRejected(f)}</p>}
                <EvidenceLinks links={f.evidence} />
              </li>
            ))}
          </ul>
        </BriefPanel>
      </div>

      <BriefPanel id="b-next" title="Read next" lead={LEADS.next} q={qTop}>
        <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          {top ? (
            <div className="min-w-0 space-y-3">
              <p className="label text-ink-3">Start with this route</p>
              <p className="text-heading-s wrap-anywhere text-snow">{routeLine(top)}</p>
              <div className="flex flex-wrap items-center gap-2">
                <VerdictChip verdict={top.verdict === "unknown" ? "unknown" : "reachable"}>{top.verdict}</VerdictChip>
                <span className="text-body-s text-ink-3">{top.hops} {plural(top.hops, "hop")} · {top.id}</span>
              </div>
              <ul className="space-y-1.5">
                {top.evidence.slice(0, 7).map((e) => (
                  <li key={`${e.file}:${e.line}`} className="min-w-0 rounded-sm border border-line bg-canvas/70 px-2.5 py-1.5 font-mono text-code">
                    <a href={acmeEvidenceUrl(e.file, e.line)} target="_blank" rel="noreferrer" className="break-all text-snow underline decoration-line-hover underline-offset-4">{e.file}:{e.line}</a>
                    {e.excerpt && <p className="mt-0.5 wrap-anywhere text-ink-3">{e.excerpt}</p>}
                  </li>
                ))}
              </ul>
              <Link href={`/explore?route=${encodeURIComponent(top.id)}`} className={buttonVariants({ size: "sm" })}>
                Walk this route in the explorer<ArrowRightIcon data-icon="inline-end" />
              </Link>
            </div>
          ) : <p className="text-body-s text-ink-3">No open route to read.</p>}
          <ul className="space-y-2">
            {readNextItems(null).map((it) => (
              <li key={it.href}>
                <Link href={it.href!} className={cn("block rounded-md border border-line px-3 py-2.5 transition-colors hover:bg-snow/[0.04]")}>
                  <span className="text-body-m text-snow">{it.text}</span>
                  <span className="block text-body-s text-ink-3">{it.detail && it.detail.charAt(0).toUpperCase() + it.detail.slice(1)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </BriefPanel>
    </div>
  );
}
