import { VerdictChip } from "@/components/VerdictChip";
import { useSite } from "@/lib/DataProvider";
import { bestFix, closesCount, groupByJewel } from "@/lib/data";
import { useExplore } from "@/lib/explore-store";
import type { View } from "@/lib/url-state";
import { cn } from "@/lib/utils";

const TH = "label px-3 py-2.5 text-left text-ink-3";
const TD = "px-3 py-3 align-top";

/** Every route as a plain table. Picking one opens it in the 3D view (or flat when 3D is unavailable). */
export function TableView({ openIn }: { openIn: View }) {
  const { data } = useSite();
  const route = useExplore((s) => s.route);
  const open = (id: string) => useExplore.getState().set({ route: id, pitch: 0, cut: false, view: openIn });
  const findings = groupByJewel(data.findings).flatMap((g) => g.findings);
  return (
    <div className="size-full overflow-auto">
      <table className="w-full min-w-[880px] border-collapse text-body-s">
        <caption className="sr-only">All {data.stats.routes} routes from a foothold to a crown jewel</caption>
        <thead className="sticky top-0 bg-panel shadow-[0_1px_0_var(--color-line-strong)]">
          <tr>
            <th scope="col" className={TH}>ID</th>
            <th scope="col" className={TH}>Foothold</th>
            <th scope="col" className={TH}>Crown jewel</th>
            <th scope="col" className={TH}>Verdict</th>
            <th scope="col" className={cn(TH, "text-right")}>Pitches</th>
            <th scope="col" className={TH}>Best tested fix</th>
            <th scope="col" className={cn(TH, "text-right")}>Closes</th>
          </tr>
        </thead>
        <tbody>
          {findings.map((f) => {
            const fix = bestFix(f);
            return (
              <tr
                key={f.id}
                onClick={() => open(f.id)}
                className={cn("cursor-pointer border-b border-line transition-colors duration-150 hover:bg-snow/[0.04]", f.id === route && "bg-lift")}
              >
                <td className={TD}>
                  <button type="button" onClick={(e) => { e.stopPropagation(); open(f.id); }} className="rounded-xs font-mono text-code whitespace-nowrap text-snow underline decoration-line-hover underline-offset-4 transition-colors hover:decoration-snow">
                    {f.id}
                  </button>
                </td>
                <td className={cn(TD, "text-snow")}>{f.foothold.name}</td>
                <td className={cn(TD, "whitespace-nowrap text-ink-2")}>{f.jewel.name}</td>
                <td className={TD}>
                  <VerdictChip verdict={f.verdict === "unknown" ? "unknown" : "reachable"}>{f.verdict}</VerdictChip>
                </td>
                <td className={cn(TD, "text-right text-ink-2 tabular-nums")}>{f.hops.length}</td>
                <td className={cn(TD, "text-ink-2")}>
                  {fix ? fix.title : f.exception ? <span className="text-chalk">Accepted risk until {f.exception.expires}</span> : <span className="text-ink-3">None tested</span>}
                </td>
                <td className={cn(TD, "text-right whitespace-nowrap text-ink-2 tabular-nums")}>{fix ? `Closes ${closesCount(fix)}` : "–"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
