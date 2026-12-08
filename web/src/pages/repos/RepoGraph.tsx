import { useMemo, useState } from "react";
import type { RepoFinding } from "@/lib/repos";
import { cn } from "@/lib/utils";

const W = 1000, COLX = [190, 480, 700], TOP = 40, ROW = 30;
const short = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

/**
 * Footholds on the left, jobs in the middle, what the jobs hold on the right: every route of the repository's
 * scan as lines through those three columns. Hover a node to light its routes. Orange is reachable, dashed is a
 * hop the scan could not decide (a cloud role whose trust policy was not scanned, an agent).
 */
export function RepoGraph({ findings }: { findings: RepoFinding[] }) {
  const [hot, setHot] = useState<string | null>(null);
  const { cols, edges, height } = useMemo(() => {
    const cols: string[][] = [[], [], []];
    const add = (c: number, n: string) => { if (!cols[c].includes(n)) cols[c].push(n); };
    const edges = new Map<string, { a: string; b: string; ca: number; cb: number; unknown: boolean; ids: string[] }>();
    for (const f of findings) {
      const r = f.route;
      if (r.length < 2) continue;
      const first = r[0], last = r[r.length - 1], mids = r.slice(1, -1);
      const job = mids[mids.length - 1] ?? first;
      add(0, first); add(2, last);
      if (mids.length) add(1, job);
      const unknown = f.verdict === "unknown";
      const link = (a: string, ca: number, b: string, cb: number, u: boolean) => {
        const k = `${ca}:${a}>${cb}:${b}`;
        const e = edges.get(k) ?? { a, b, ca, cb, unknown: u, ids: [] };
        e.unknown = e.unknown && u;
        e.ids.push(f.id);
        edges.set(k, e);
      };
      if (mids.length) {
        link(first, 0, job, 1, unknown && f.hop_types[0] === "CAN_INSTRUCT");
        link(job, 1, last, 2, unknown && f.hop_types[f.hop_types.length - 1] !== "CAN_RUN_CODE_IN");
      } else link(first, 0, last, 2, unknown);
    }
    const height = TOP + Math.max(...cols.map((c) => c.length), 1) * ROW + 10;
    return { cols, edges: [...edges.values()], height };
  }, [findings]);

  if (!findings.length) return <p className="text-body-s text-ink-3">No route: no foothold reaches a secret, token, cloud role or runner.</p>;
  const y = (c: number, n: string) => {
    const col = cols[c];
    const pad = ((Math.max(...cols.map((x) => x.length)) - col.length) * ROW) / 2;
    return TOP + pad + col.indexOf(n) * ROW + ROW / 2;
  };
  const lit = (ids: string[]) => !hot || ids.some((id) => findings.find((f) => f.id === id)?.route.includes(hot));
  const heads = ["Who can start it", "CI job", "What the job holds"];

  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${height}`} className="w-full min-w-[42rem]" role="img" aria-label="Routes from footholds through CI jobs to what the jobs hold">
        {heads.map((h, i) => (
          <text key={h} x={COLX[i]} y={16} textAnchor="middle" className="fill-ink-3 font-sans" fontSize={12} fontWeight={520}>{h}</text>
        ))}
        <g fill="none">
          {edges.map((e, i) => {
            const y1 = y(e.ca, e.a), y2 = y(e.cb, e.b), x1 = COLX[e.ca] + 6, x2 = COLX[e.cb] - 6, mx = (x1 + x2) / 2;
            return (
              <path
                key={i} d={`M${x1} ${y1}C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}`}
                stroke={lit(e.ids) ? "var(--color-rope)" : "var(--color-ink-4)"} strokeOpacity={lit(e.ids) ? 0.9 : 0.35}
                strokeWidth={Math.min(1 + e.ids.length * 0.5, 4)} strokeDasharray={e.unknown ? "5 4" : undefined}
              />
            );
          })}
        </g>
        {cols.map((col, c) => col.map((n) => {
          const cy = y(c, n), on = hot === n;
          const anchor = c === 0 ? "end" : c === 2 ? "start" : "middle";
          const tx = c === 0 ? COLX[0] - 12 : c === 2 ? COLX[2] + 12 : COLX[1];
          return (
            <g key={`${c}:${n}`} onMouseEnter={() => setHot(n)} onMouseLeave={() => setHot(null)} className="cursor-default">
              <title>{n}</title>
              <circle cx={COLX[c]} cy={cy} r={c === 2 ? 6 : 5} className={cn(c === 2 ? "fill-rope" : "fill-snow", on && "stroke-snow")} strokeWidth={2} />
              <text x={tx} y={c === 1 ? cy - 9 : cy + 4} textAnchor={anchor} fontSize={12} className={cn("font-sans", on ? "fill-snow" : "fill-ink-2")}>
                {short(n, c === 1 ? 34 : c === 2 ? 40 : 26)}
              </text>
            </g>
          );
        }))}
      </svg>
    </div>
  );
}
