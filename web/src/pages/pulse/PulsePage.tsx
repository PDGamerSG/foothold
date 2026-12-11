import { ArrowRightIcon, ChevronDownIcon, XIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "wouter";
import { AppShell } from "@/components/AppShell";
import { CodeBlock } from "@/components/CodeBlock";
import { ExportButton } from "@/components/ExportButton";
import { Kicker } from "@/components/Kicker";
import { ListenButton } from "@/components/ListenButton";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { acmeEvidenceUrl, SOURCE_REPO } from "@/lib/briefing";
import {
  ALL, categoryOrder, countRisks, describePulseFilter, filterRisks, loadPulse, NO_PULSE_FILTER, pulseMarkdown, riskSpeech,
  fileAt, routeText, SEVERITIES, type Pulse, type PulseFilter, type PulseSource, type Risk, type Severity,
} from "@/lib/pulse";
import { useSessionState } from "@/lib/useSessionState";
import { cn } from "@/lib/utils";
import { plural } from "@/lib/words";
import { Footer } from "@/pages/landing/sections/Footer";

const SEVERITY_CHIP: Record<Severity, "reachable" | "unknown" | "neutral"> = { high: "reachable", medium: "unknown", low: "neutral" };
/** Evidence paths are relative to the Acme inputs; a path from the repository root is linked as it is. */
const fileUrl = (file: string, line: number | null) => file.startsWith("fixtures/")
  ? `${SOURCE_REPO}/blob/main/${file}${line && line > 0 ? `#L${line}` : ""}`
  : acmeEvidenceUrl(file, line);

/** A filter chip: pressed shows the orange tint. */
function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button" aria-pressed={on} onClick={onClick}
      className={cn(
        "inline-flex min-h-7 items-center gap-1.5 rounded-2xl border px-3 py-1 text-left text-body-s leading-snug transition-colors",
        on ? "border-rope/40 bg-rope-tint text-rope" : "border-line-strong bg-raised text-ink-2 hover:border-line-hover hover:text-snow",
      )}
    >
      {children}
    </button>
  );
}

function Source({ s }: { s: PulseSource }) {
  if (s.kind === "meeting") {
    return (
      <li className="min-w-0 rounded-md border border-line bg-canvas/70 px-3 py-2">
        <p className="label text-ink-3">
          Said on a call · <Link href={`/meetings#${encodeURIComponent(s.utterance)}`} className="text-ink-2 underline decoration-line-hover underline-offset-4 hover:text-snow">
            {s.title}{s.date && `, ${s.date}`}{s.start && ` at ${s.start}`}
          </Link>
        </p>
        <p className="mt-1 text-body-s text-snow"><span className="font-medium">{s.speaker || "Someone"}:</span> “{s.text}”</p>
      </li>
    );
  }
  const at = fileAt(s);
  return (
    <li className="min-w-0 rounded-md border border-line bg-canvas/70 px-3 py-2">
      <p className="label text-ink-3">{s.kind === "evidence" ? "Evidence" : "Config"}</p>
      <a href={fileUrl(s.file, s.line)} target="_blank" rel="noreferrer" className="font-mono text-code break-all text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow">
        {at}
      </a>
      {s.excerpt && <p className="mt-0.5 font-mono text-code break-all text-ink-2">{s.excerpt}</p>}
    </li>
  );
}

function RiskCard({ r, category }: { r: Risk; category: string }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="surface min-w-0 space-y-4 rounded-lg p-5" id={r.id}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-80 space-y-2">
          <p className="flex flex-wrap items-center gap-2">
            <VerdictChip verdict={SEVERITY_CHIP[r.severity]}>{r.severity}</VerdictChip>
            <span className="label text-ink-3">{category}</span>
            <span className="font-mono text-code text-ink-3">{r.id}</span>
          </p>
          <h3 className="text-heading-s wrap-anywhere text-snow">{r.title}</h3>
          <p className="max-w-3xl text-body-m text-ink-2">{r.reason}</p>
        </div>
        <ListenButton text={riskSpeech(r)} label={r.title} />
      </div>

      {r.finding && (
        <Link
          href={`/explore?route=${encodeURIComponent(r.finding.id)}`}
          className="group flex items-start gap-3 rounded-md border border-line bg-raised px-3 py-2 transition-colors hover:border-line-strong"
        >
          <span aria-hidden className={cn("mt-1 h-7 w-[3px] shrink-0 rounded-full", r.finding.verdict === "unknown" ? "bg-chalk" : "bg-rope")} />
          <span className="min-w-0 flex-1">
            <span className="block text-body-s font-medium text-snow">{r.finding.foothold} to {r.finding.jewel}</span>
            <span className="block text-body-s wrap-anywhere text-ink-3">{routeText(r.finding.route)}</span>
          </span>
          <span className="shrink-0 font-mono text-code text-ink-3 group-hover:text-snow">{r.finding.id}</span>
        </Link>
      )}

      {r.sources.length > 0 && (
        <div className="space-y-2">
          <p className="label text-ink-3">Sources</p>
          <ul className="grid gap-2 md:grid-cols-2">{r.sources.map((s, i) => <Source key={i} s={s} />)}</ul>
        </div>
      )}

      {r.cypher && (
        <div>
          <button
            type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
          >
            <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
            {open ? "Hide the query" : "Query"}
          </button>
          {open && <CodeBlock code={r.cypher} lang="cypher" className="mt-2" />}
        </div>
      )}
    </li>
  );
}

function Loaded({ p }: { p: Pulse }) {
  const [filter, setFilter] = useSessionState<PulseFilter>("pulse.filter", NO_PULSE_FILTER);
  const all = countRisks(p.risks);
  const order = categoryOrder(p);
  const rows = useMemo(() => filterRisks(p.risks, filter), [p.risks, filter]);
  const on = filter.category !== ALL || filter.severity !== ALL;
  const set = (patch: Partial<PulseFilter>) => setFilter({ ...filter, ...patch });
  const build = () => pulseMarkdown(p, rows, on ? { filters: describePulseFilter(filter, p.categories), total: p.risks.length } : {});

  return (
    <div className="space-y-8">
      <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-4">
        <Stat value={p.risks.length} label="Risks" tone="rope" />
        {SEVERITIES.map((s) => <Stat key={s} value={all.bySeverity[s]} label={`${s[0].toUpperCase()}${s.slice(1)} severity`} tone={s === "high" ? "rope" : "snow"} />)}
      </div>

      <section aria-labelledby="kinds" className="space-y-3">
        <h2 id="kinds" className="text-heading-m text-snow">What the calls and the graph disagree on</h2>
        <ul className="grid gap-3 md:grid-cols-2">
          {order.map((c) => (
            <li key={c} className="flex items-start gap-4 rounded-lg border border-line bg-raised px-4 py-3">
              <span className="font-display text-heading-m text-snow tabular-nums">{all.byCategory[c] ?? 0}</span>
              <span className="min-w-0 space-y-0.5">
                <span className="block text-body-s font-medium text-snow">{p.categories[c].label}</span>
                {p.categories[c].why && <span className="block text-body-s text-ink-3">{p.categories[c].why}</span>}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="risks" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <h2 id="risks" className="text-heading-m text-snow">Risks, worst first</h2>
            <p className="text-body-s text-ink-3">Filter by kind or severity. The brief you download holds the risks shown here.</p>
          </div>
          <ExportButton label="Download brief" filename="foothold-pulse.md" build={build} disabled={!rows.length} />
        </div>
        <div className="space-y-2.5 rounded-lg border border-line px-4 py-3">
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Kind">
            <span className="label w-16 shrink-0 text-ink-3">Kind</span>
            <Chip on={filter.category === ALL} onClick={() => set({ category: ALL })}>All ({p.risks.length})</Chip>
            {order.map((c) => (
              <Chip key={c} on={filter.category === c} onClick={() => set({ category: c })}>{p.categories[c].label} ({all.byCategory[c] ?? 0})</Chip>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Severity">
            <span className="label w-16 shrink-0 text-ink-3">Severity</span>
            <Chip on={filter.severity === ALL} onClick={() => set({ severity: ALL })}>All</Chip>
            {SEVERITIES.map((s) => (
              <Chip key={s} on={filter.severity === s} onClick={() => set({ severity: s })}>{s[0].toUpperCase()}{s.slice(1)} ({all.bySeverity[s]})</Chip>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <p className="label text-ink-3 tabular-nums" aria-live="polite">Showing {rows.length} of {p.risks.length} {plural(p.risks.length, "risk")}</p>
            {on && <Button variant="ghost" size="xs" onClick={() => setFilter(NO_PULSE_FILTER)}><XIcon />Clear</Button>}
          </div>
        </div>
        {rows.length === 0 ? (
          <div className="space-y-3 rounded-lg border border-line px-4 py-12 text-center">
            <p className="text-heading-s text-snow">Nothing matches these filters.</p>
            <p className="text-body-s text-ink-3">All {p.risks.length} {plural(p.risks.length, "risk")} are hidden. Change a filter or clear them all.</p>
            <Button variant="outline" size="sm" onClick={() => setFilter(NO_PULSE_FILTER)}>Clear filters</Button>
          </div>
        ) : (
          <ul className="space-y-4">{rows.map((r) => <RiskCard key={r.id} r={r} category={p.categories[r.category]?.label ?? r.category} />)}</ul>
        )}
      </section>
    </div>
  );
}

/** Risks found by joining what was said on security calls with what the graph still shows. */
export default function PulsePage() {
  const [p, setP] = useState<Pulse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    loadPulse()
      .then((d) => live && setP(d))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, []);

  return (
    <AppShell title="Pulse">
      <div className="mx-auto max-w-6xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Pulse" />
          <h1 className="font-display text-display-m text-snow">What the calls say, checked against the graph</h1>
          <p className="text-body-l text-ink-2">
            Security calls decide things: a route is fixed, a risk is accepted, a fix is planned. Pulse checks each of those
            against the graph. It lists calls that say a route is fixed while the graph still has it, risks accepted on a call but
            never written down, exceptions about to expire, and routes no call has talked about. Each risk links to the sentence
            and the file line behind it.
          </p>
          {p && <p className="text-body-s text-ink-3">Read from the store <span className="font-mono text-code text-ink-2">{p.store}</span>. See every call on <Link href="/meetings" className="text-snow underline underline-offset-4">Meetings</Link>.</p>}
        </header>
        {error ? (
          <div className="space-y-3 rounded-lg border border-line bg-raised px-5 py-8" role="status">
            <p className="text-heading-s text-snow">No pulse data yet.</p>
            <p className="max-w-2xl text-body-s text-ink-2">
              This site was exported without <span className="font-mono text-code">pulse.json</span>, or the file could not be read
              ({error}). Run the site data export again to build it.
            </p>
            <Link href="/meetings" className="inline-flex items-center gap-1 text-body-s text-snow underline underline-offset-4">
              Open the meetings <ArrowRightIcon aria-hidden className="size-3.5" />
            </Link>
          </div>
        ) : !p ? (
          <div className="space-y-4" aria-busy="true">
            <Skeleton className="h-24" /><Skeleton className="h-40" /><Skeleton className="h-40" />
          </div>
        ) : (
          <Loaded p={p} />
        )}
      </div>
      <Footer />
    </AppShell>
  );
}
