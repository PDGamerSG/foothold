import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import { buttonVariants } from "@/components/ui/button";
import type { SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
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
            <details open={i === 0} className="surface group overflow-hidden rounded-lg">
              <summary className="flex cursor-pointer list-none flex-wrap items-baseline gap-x-4 gap-y-2 rounded-lg p-4 transition-colors duration-150 hover:bg-snow/[0.03] [&::-webkit-details-marker]:hidden">
                <span className="w-6 font-display text-[1.3125rem] leading-none text-ink-3 tabular-nums">{s.order}</span>
                <span className="min-w-0 flex-1 basis-64 text-heading-s text-snow">{s.title}</span>
                <span className="text-body-s text-ink-3 tabular-nums">{s.lines_changed} {plural(s.lines_changed, "line")}</span>
                <span className="text-body-s text-ink-3 tabular-nums">{closes.length} {plural(closes.length, "route")} closed</span>
              </summary>
              <div className="space-y-4 border-t border-line p-4">
                {s.needs && s.needs.length > 0 && (
                  <div className="space-y-2">
                    <p className="label text-ink-3">Needs a human</p>
                    <ul className="flex flex-wrap gap-2">
                      {s.needs.map((n) => (
                        <li key={n}><VerdictChip verdict="unknown">{n}</VerdictChip></li>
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
                          <Link href={`/explore?route=${id}`} className={cn(buttonVariants({ variant: "secondary", size: "xs" }), "font-mono")}>{id}</Link>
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
