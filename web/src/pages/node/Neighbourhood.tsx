import { useId, useMemo } from "react";
import { Link } from "wouter";
import type { Database } from "@/lib/live";
import { kindOf, nodeHref, radialLabel, radialLayout, relMeaning, relPhrase, ringLabel, shorten, trimLine, type RelGroup } from "@/lib/node";
import { useMediaQuery } from "@/lib/useMediaQuery";

const WIDE = { width: 640, height: 640, radius: 150, max: 24, chars: 22, font: 12 };
const NARROW = { width: 380, height: 380, radius: 82, max: 12, chars: 15, font: 11 };
const CENTER_R = 15, DOT_R = 6;

/** Halo behind text drawn over lines: the panel's own colour, painted under the glyphs. */
const HALO = { stroke: "var(--color-raised)", strokeWidth: 4, paintOrder: "stroke", strokeLinejoin: "round" } as const;

/**
 * The node in the centre (rope orange) and its neighbours on a ring, those of one relationship type side by side.
 * Arrows run the way each fact runs. Each neighbour is a link to its own page: Tab reaches them, hover names them.
 */
export function Neighbourhood({ groups, name, db }: { groups: RelGroup[]; name: string; db: Database }) {
  const narrow = useMediaQuery("(max-width: 639px)");
  const cfg = narrow ? NARROW : WIDE;
  const layout = useMemo(() => radialLayout(groups, cfg), [groups, cfg]);
  const id = `nb${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  if (!layout.nodes.length) {
    return <p className="text-body-s text-ink-3">This node has no relationships: nothing points at it and it points at nothing.</p>;
  }
  const { cx, cy } = layout;
  const me = shorten(name, 40);
  return (
    <figure className="grid items-center gap-6 lg:grid-cols-[minmax(0,40rem)_minmax(0,1fr)]">
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`} className="mx-auto block w-full max-w-[40rem] font-sans"
        role="group" aria-label={`${name} and ${layout.nodes.length} of its neighbours. Each neighbour is a link to its page.`}
      >
        <defs>
          {(["strong", "quiet"] as const).map((tone) => (
            <marker
              key={tone} id={`${id}-${tone}`} viewBox="0 0 10 10" refX={9} refY={5} markerWidth={7} markerHeight={7}
              orient="auto-start-reverse" markerUnits="userSpaceOnUse"
            >
              <path d="M0,1 L10,5 L0,9 z" fill={tone === "strong" ? "var(--color-ink-2)" : "var(--color-ink-4)"} />
            </marker>
          ))}
        </defs>

        <g fill="none">
          {layout.nodes.map((n, i) => {
            const strong = relMeaning(n.type).attack;
            const l = trimLine(cx, cy, n.x, n.y, CENTER_R + 3, DOT_R + 3);
            const marker = `url(#${id}-${strong ? "strong" : "quiet"})`;
            return (
              <line
                key={i} x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2}
                stroke={strong ? "var(--color-ink-2)" : "var(--color-ink-4)"} strokeWidth={strong ? 1.5 : 1}
                strokeOpacity={strong ? 0.9 : 0.8} strokeDasharray={n.verdict === "unknown" ? "4 3" : undefined}
                markerEnd={n.out ? marker : undefined} markerStart={n.out ? undefined : marker}
              />
            );
          })}
        </g>

        {layout.groups.map((g, i) => (
          <text key={i} x={g.x} y={g.y + 4} textAnchor="middle" fontSize={cfg.font - 1} className="fill-ink-3" style={HALO}>
            <title>{`${relPhrase(g.type, g.out)}: ${relMeaning(g.type).meaning}`}</title>
            {shorten(relMeaning(g.type).verb, narrow ? 12 : 18)}
          </text>
        ))}

        <circle cx={cx} cy={cy} r={CENTER_R} fill="var(--color-rope)"><title>{`${name}: the node this page is about`}</title></circle>

        {layout.nodes.map((n, i) => {
          const kind = kindOf(n.label).title;
          const verb = relMeaning(n.type).verb;
          const phrase = n.out ? `${me} ${verb} ${n.name}` : `${n.name} ${verb} ${me}`;
          const tip = `${n.name} (${kind}). ${phrase}.${n.verdict === "unknown" ? " The scan could not decide whether this step works." : ""}`;
          const t = radialLabel(n.angle, n.x, n.y, DOT_R + 6);
          return (
            <Link key={i} href={nodeHref(n.key, db)} aria-label={`${tip} Open its page.`} className="group cursor-pointer outline-none">
              <title>{tip}</title>
              <circle cx={n.x} cy={n.y} r={DOT_R + 5} fill="none" stroke="var(--color-rope)" strokeWidth={2} className="opacity-0 group-focus-visible:opacity-100" />
              <circle
                cx={n.x} cy={n.y} r={DOT_R} fill="var(--color-panel)" stroke="var(--color-ink-2)" strokeWidth={1.5}
                className="transition-[stroke] duration-150 group-hover:stroke-snow group-focus-visible:stroke-snow"
              />
              <text
                x={t.x} y={t.y} dy="0.35em" textAnchor={t.anchor} transform={`rotate(${t.rotate.toFixed(2)} ${t.x.toFixed(2)} ${t.y.toFixed(2)})`}
                fontSize={cfg.font} className="fill-ink-2 transition-[fill] duration-150 group-hover:fill-snow group-focus-visible:fill-snow" style={HALO}
              >
                {shorten(ringLabel(n), cfg.chars)}
              </text>
            </Link>
          );
        })}
      </svg>

      <figcaption className="space-y-4 text-body-s text-ink-3">
        <p>
          The <span className="text-rope">orange dot</span> is this node. Each line is one relationship; the arrow runs the way the
          fact runs. Bright lines are steps an attacker could take. Faint lines are records about the scan: routes, fixes,
          evidence. A dashed line is a step the scan could not decide.
        </p>
        <ul className="space-y-1.5">
          {groups.map((g) => (
            <li key={`${g.type}:${g.out}`} className="flex items-baseline justify-between gap-3">
              <span className="min-w-0 text-ink-2">{relPhrase(g.type, g.out)}</span>
              <span className="shrink-0 font-display text-heading-s text-snow tabular-nums">{g.total}</span>
            </li>
          ))}
        </ul>
        {layout.hidden > 0 ? (
          <p className="text-ink-2">
            <span className="font-display text-heading-s text-rope">+{layout.hidden} more</span> not drawn. Relationships, below, lists them by type.
          </p>
        ) : null}
        <p>Select a node, or Tab to it and press Enter, to open its page.</p>
      </figcaption>
    </figure>
  );
}
