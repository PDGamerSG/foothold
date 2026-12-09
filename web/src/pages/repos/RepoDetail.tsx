import { ExternalLinkIcon } from "lucide-react";
import { ExportButton } from "@/components/ExportButton";
import { Stat } from "@/components/Stat";
import { buttonVariants } from "@/components/ui/button";
import { KIND_LABEL, lineUrl, type RepoCheck, type RepoResult } from "@/lib/repos";
import { rankRoutes, repoRoutesFromScans, routesMarkdown, warningsFrom, warningsMarkdown, warningsSarif } from "@/lib/queue";
import { cn } from "@/lib/utils";
import { MiniTable } from "@/pages/dashboard/marks";
import { RepoGraph } from "./RepoGraph";

const SEV = {
  high: "bg-rope-fill text-on-rope ring-rope-edge",
  medium: "bg-rope-tint text-rope ring-rope/40",
  low: "bg-lift text-ink-2 ring-transparent",
} as const;

export function SeverityChip({ s }: { s: RepoCheck["severity"] }) {
  return <span className={cn("label inline-flex shrink-0 items-center rounded-xs px-1.5 py-[3px] capitalize ring-1 ring-inset", SEV[s])}>{s}</span>;
}

function Section({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="surface space-y-3 rounded-lg p-4 md:p-5">
      <div className="space-y-0.5">
        <h2 className="text-heading-m text-snow">{title}</h2>
        {sub && <p className="text-body-s text-ink-3">{sub}</p>}
      </div>
      {children}
    </section>
  );
}

/** One repository's routes and warnings as a Markdown brief, with links to the lines on GitHub. */
function repoBrief(r: RepoResult, source: string): string {
  const routes = rankRoutes(repoRoutesFromScans([r]));
  const warnings = warningsFrom([r]);
  const meta = { origin: window.location.origin, workspace: r.repo, date: new Date().toISOString().slice(0, 10), filters: "none", source };
  return `${routesMarkdown(routes, { ...meta, total: routes.length })}\n${warningsMarkdown(warnings, { ...meta, total: warnings.length })}`;
}

/** One repository's scan: what reaches what, the checks with links to the lines, and the graph queries. */
export function RepoDetail({ r, source }: { r: RepoResult; source: string }) {
  const s = r.summary;
  const checks = r.checks.filter((c) => c.severity !== "low");
  const lows = r.checks.filter((c) => c.severity === "low");
  return (
    <div className="space-y-6">
      <header className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="font-display text-display-m break-all text-snow">{r.repo}</h1>
          {r.fork && <span className="label rounded-xs px-1.5 py-[3px] text-ink-2 ring-1 ring-line-strong">fork</span>}
          <a href={`https://github.com/${r.repo}`} target="_blank" rel="noopener" className={buttonVariants({ variant: "ghost", size: "sm" })}>
            GitHub<ExternalLinkIcon data-icon="inline-end" />
          </a>
          <span className="flex flex-wrap gap-2 sm:ml-auto">
            <ExportButton label="Brief (.md)" filename={`foothold-${r.repo.replace("/", "-")}.md`} build={() => repoBrief(r, source)} />
            <ExportButton
              label="SARIF" type="application/sarif+json" filename={`foothold-${r.repo.replace("/", "-")}.sarif`}
              build={() => warningsSarif(warningsFrom([r]))} disabled={r.checks.length === 0}
            />
          </span>
        </div>
        {r.description && <p className="max-w-3xl text-body-m text-ink-2">{r.description}</p>}
        <p className="label text-ink-3">
          {source} · commit <span className="font-mono">{r.sha.slice(0, 7) || "unknown"}</span> · {r.workflows} workflows, {r.jobs} jobs ·{" "}
          {r.graph.nodes} nodes and {r.graph.relationships} relationships in Relate
        </p>
      </header>

      <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-5">
        <Stat value={s.routes} label="Routes to what a job holds" />
        <Stat value={s.from_anyone} label="From any GitHub user" />
        <Stat value={s.high} label="High checks" />
        <Stat value={s.medium} label="Medium checks" />
        <Stat value={s.low} label="Low checks" />
      </div>

      <Section title="Who can reach what" sub="Every route the graph holds. Dashed lines are hops the scan could not decide.">
        <RepoGraph findings={r.findings} />
      </Section>

      {r.findings.length > 0 && (
        <Section title="Routes" sub="Each route, its verdict and the first workflow line it rests on.">
          <ul className="divide-y divide-line">
            {r.findings.slice(0, 40).map((f) => {
              const ev = f.evidence.find(Boolean);
              return (
                <li key={f.id} className="flex flex-col gap-1 py-2.5 md:flex-row md:items-baseline md:gap-4">
                  <span className={cn("label w-20 shrink-0", f.verdict === "reachable" ? "text-rope" : "text-ink-3")}>{f.verdict}</span>
                  <span className="min-w-0 flex-1 text-body-s text-ink-2 wrap-anywhere">
                    {f.route.map((n, i) => (
                      <span key={i}>{i > 0 && <span className="text-ink-4"> → </span>}<span className={i === 0 || i === f.route.length - 1 ? "text-snow" : undefined}>{n}</span></span>
                    ))}
                    <span className="ml-2 label text-ink-3">{KIND_LABEL[f.kind] ?? f.kind}</span>
                  </span>
                  {ev && (
                    <a href={lineUrl(r.repo, r.sha, ev.file, ev.line)} target="_blank" rel="noopener" className="shrink-0 font-mono text-code text-ink-3 hover:text-snow">
                      {ev.file.replace(".github/workflows/", "")}:{ev.line}
                    </a>
                  )}
                </li>
              );
            })}
          </ul>
          {r.findings.length > 40 && <p className="text-body-s text-ink-3">{r.findings.length - 40} more routes not shown.</p>}
        </Section>
      )}

      <Section title="Checks" sub={checks.length ? "High and medium, with the line on GitHub." : "No high or medium check fired."}>
        <ul className="divide-y divide-line">
          {checks.slice(0, 60).map((c, i) => (
            <li key={i} className="flex flex-col gap-1.5 py-2.5 md:flex-row md:items-baseline md:gap-4">
              <SeverityChip s={c.severity} />
              <div className="min-w-0 flex-1 space-y-0.5">
                <p className="text-body-s text-snow">{c.title} <span className="text-ink-3">in {c.job}</span></p>
                <p className="text-body-s text-ink-3 wrap-anywhere">{c.detail}</p>
              </div>
              <a href={lineUrl(r.repo, r.sha, c.file, c.line)} target="_blank" rel="noopener" className="shrink-0 font-mono text-code text-ink-3 hover:text-snow">
                {c.file.replace(".github/workflows/", "")}{c.line ? `:${c.line}` : ""}
              </a>
            </li>
          ))}
        </ul>
        {lows.length > 0 && <p className="text-body-s text-ink-3">{lows.length} low checks (jobs with no permissions block) not listed.</p>}
      </Section>

      {Object.entries(r.queries).filter(([, q]) => q.rows.length).length > 0 && (
        <div className="grid gap-6 lg:grid-cols-2">
          {Object.entries(r.queries).filter(([, q]) => q.rows.length).map(([name, q]) => {
            const cols = Object.keys(q.rows[0]).filter((c) => c !== "key" && c !== "edge");
            return (
              <Section key={name} title={name} sub={q.question}>
                <MiniTable columns={cols} rows={q.rows.map((row) => cols.map((c) => row[c] as never))} limit={8} />
              </Section>
            );
          })}
        </div>
      )}
    </div>
  );
}
