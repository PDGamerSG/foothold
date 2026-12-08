import { Link } from "wouter";
import { VerdictChip } from "@/components/VerdictChip";
import { cellText, type Cell } from "@/lib/live";
import { cn } from "@/lib/utils";

export interface Bar { label: string; sub?: string; value: number; title?: string; href?: string }

/**
 * Ranked horizontal bars, one series: thin bars with a 4 px rounded data end anchored at zero, the value as text
 * beside each bar, and the full row text on hover. No legend: the panel title names the measure.
 */
export function BarList({ bars, max, unit, empty = "No rows." }: { bars: Bar[]; max?: number; unit: string; empty?: string }) {
  if (!bars.length) return <p className="text-body-s text-ink-3">{empty}</p>;
  const top = max ?? Math.max(...bars.map((b) => b.value), 1);
  return (
    <ol className="space-y-2.5">
      {bars.map((b, i) => {
        const label = (
          <span className="block min-w-0 truncate text-body-s text-ink-2 group-hover:text-snow">
            {b.label}{b.sub && <span className="text-ink-3"> · {b.sub}</span>}
          </span>
        );
        return (
          <li key={`${b.label}-${i}`} className="group" title={b.title ?? `${b.label}: ${b.value} ${unit}`}>
            <div className="flex items-baseline justify-between gap-3">
              {b.href ? <Link href={b.href} className="min-w-0 rounded-sm">{label}</Link> : label}
              <span className="shrink-0 font-display text-heading-s text-snow tabular-nums">{b.value}</span>
            </div>
            <div className="mt-1 h-2 rounded-r-xs bg-lift/60" aria-hidden>
              <div className="h-2 rounded-r-xs bg-rope transition-[width] duration-500 ease-out" style={{ width: `${Math.max(2, (b.value / top) * 100)}%` }} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** Rows as a compact table. Lists in a cell are joined with commas; long cells wrap. */
export function MiniTable({ columns, rows, labels, limit = 12 }: { columns: string[]; rows: Cell[][]; labels?: Record<string, string>; limit?: number }) {
  if (!rows.length) return <p className="text-body-s text-ink-3">No rows.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-body-s">
        <thead>
          <tr className="border-b border-line">
            {columns.map((c) => <th key={c} scope="col" className="label py-1.5 pr-4 font-medium text-ink-3">{labels?.[c] ?? c.replaceAll("_", " ")}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, limit).map((r, i) => (
            <tr key={i} className="border-b border-line/60 last:border-0">
              {r.map((c, j) => (
                <td key={j} className={cn("py-1.5 pr-4 align-top wrap-anywhere", typeof c === "number" ? "font-display text-snow tabular-nums" : "text-ink-2", cellText(c).length <= 14 && "whitespace-nowrap")}>{cellText(c)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > limit && <p className="mt-2 text-body-s text-ink-3">{rows.length - limit} more rows not shown.</p>}
    </div>
  );
}

/** Footholds down the side, crown jewels across: each cell is the route's verdict and hop count, linked to the explorer. */
export function RouteMatrix({ rows }: { rows: { foothold: string; jewel: string; verdict: string; id: string; hops: number }[] }) {
  const footholds = [...new Set(rows.map((r) => r.foothold))].sort();
  const jewels = [...new Set(rows.map((r) => r.jewel))].sort();
  const at = new Map(rows.map((r) => [`${r.foothold}\u0000${r.jewel}`, r]));
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-body-s">
        <thead>
          <tr className="border-b border-line">
            <th scope="col" className="label py-1.5 pr-4 font-medium text-ink-3">Foothold</th>
            {jewels.map((j) => <th key={j} scope="col" className="label py-1.5 pr-4 font-medium text-ink-3">{j}</th>)}
          </tr>
        </thead>
        <tbody>
          {footholds.map((f) => (
            <tr key={f} className="border-b border-line/60 last:border-0">
              <th scope="row" className="py-2 pr-4 font-normal text-ink-2">{f}</th>
              {jewels.map((j) => {
                const r = at.get(`${f}\u0000${j}`);
                return (
                  <td key={j} className="py-2 pr-4">
                    {r ? (
                      <Link href={`/explore?route=${r.id}`} className="inline-flex items-center gap-2 rounded-sm" title={`${r.id}: ${r.verdict} in ${r.hops} hops. Open in the explorer.`}>
                        <VerdictChip verdict={r.verdict === "unknown" ? "unknown" : r.verdict === "reachable" ? "reachable" : "neutral"}>{r.verdict}</VerdictChip>
                        <span className="text-ink-3 tabular-nums">{r.hops} hops</span>
                      </Link>
                    ) : <span className="text-ink-4" aria-label="no route">·</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
