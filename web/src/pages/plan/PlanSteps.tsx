import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import type { SiteData } from "@/lib/types";
import { plural } from "@/lib/words";

/** The diff for a plan step: the fix with the same candidate id carries the step's own patch. */
function stepDiff(data: SiteData, candidate: string): string | null {
  for (const f of data.findings) {
    const fx = f.fixes.find((x) => x.candidate === candidate && x.diff);
    if (fx) return fx.diff;
  }
  return null;
}

export function PlanSteps({ data }: { data: SiteData }) {
  const plan = data.plan;
  if (!plan) return null;
  return (
    <ol className="space-y-3">
      {plan.steps.map((s, i) => {
        const closes = data.remediations.find((r) => r.candidate === s.candidate)?.closed ?? [];
        const diff = stepDiff(data, s.candidate);
        return (
          <li key={s.order}>
            <details open={i === 0} className="group rounded-md border border-line bg-raised">
              <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-2 p-4 focus-visible:outline-2 focus-visible:outline-rope [&::-webkit-details-marker]:hidden">
                <span className="label text-rope">{String(s.order).padStart(2, "0")}</span>
                <span className="min-w-0 flex-1 basis-64 text-heading-s text-snow">{s.title}</span>
                <span className="label text-ink-3">{s.lines_changed} {plural(s.lines_changed, "line")}</span>
                <span className="label text-ink-3">{closes.length} {plural(closes.length, "route")} closed</span>
              </summary>
              <div className="space-y-4 border-t border-line p-4">
                {s.needs && s.needs.length > 0 && (
                  <div className="space-y-2">
                    <p className="label text-ink-3">Needs a human</p>
                    <ul className="flex flex-wrap gap-2">
                      {s.needs.map((n) => (
                        <li key={n}><VerdictChip verdict="unknown" className="normal-case tracking-normal">{n}</VerdictChip></li>
                      ))}
                    </ul>
                  </div>
                )}
                {closes.length > 0 && (
                  <div className="space-y-2">
                    <p className="label text-ink-3">Closes</p>
                    <ul className="flex flex-wrap gap-2">
                      {closes.map((id) => (
                        <li key={id}>
                          <Link href={`/explore?route=${id}`} className="rounded-sm bg-panel px-2 py-1 font-mono text-code text-ink-2 hover:text-snow focus-visible:outline-2 focus-visible:outline-rope">{id}</Link>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {diff && <CodeBlock code={diff} lang="diff" />}
              </div>
            </details>
          </li>
        );
      })}
    </ol>
  );
}
