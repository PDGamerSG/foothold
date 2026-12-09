import { ArrowLeftIcon, ArrowRightIcon, ExternalLinkIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { DataNote } from "@/components/DataNote";
import { VerdictChip } from "@/components/VerdictChip";
import { Button, buttonVariants } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import type { Cell, Database, LiveResult } from "@/lib/live";
import {
  displayName, evidenceFallback, graphPhrase, groupsFallback, headerFallback, kindOf, nodeHref, parseGroups, relMeaning, relPhrase,
  removalFallback, repoOfFile, ROUTE_LABELS, routesFallback, splitProps, type RelGroup,
} from "@/lib/node";
import { lineUrl } from "@/lib/repos";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { setWorkspace } from "@/lib/workspace";
import { EVIDENCE_CYPHER, EXISTS_CYPHER, GROUPS_CYPHER, HEADER_CYPHER, removalCypher, routesCypher } from "./cypher";
import { Neighbourhood } from "./Neighbourhood";
import { asObjects, KindChip, num, QueryPanel, SavedCopyNote, str, Unreachable, useRepoShas, Waiting } from "./parts";
import { StatePanel } from "./StatePanel";

const linkCls = "text-snow underline decoration-line-hover underline-offset-4 transition-colors hover:decoration-snow";
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const verdictTone = (v: string) => (v === "reachable" ? "reachable" : v === "unknown" ? "unknown" : "neutral") as "reachable" | "unknown" | "neutral";

interface Head { label: string; props: Record<string, unknown>; name: string; relationships: number; outgoing: number; incoming: number }

function parseHead(r: LiveResult | null): Head | null {
  const o = r ? asObjects(r)[0] : undefined;
  if (!o) return null;
  const labels = Array.isArray(o.labels) ? o.labels.map(String) : [str(o.labels)];
  const props = (o.props && typeof o.props === "object" && !Array.isArray(o.props) ? o.props : {}) as Record<string, unknown>;
  return { label: labels[0] ?? "", props, name: str(o.name), relationships: num(o.relationships), outgoing: num(o.outgoing), incoming: num(o.incoming) };
}

/** /node/:key: one node, panel by panel. */
export function NodeDetail({ nodeKey, db, onName }: { nodeKey: string; db: Database; onName: (name: string) => void }) {
  const { data } = useSite();
  const headFb = useMemo(() => (db === "acme" ? headerFallback(data, nodeKey) : null), [data, db, nodeKey]);
  const params = { key: nodeKey };
  const head = useLiveQuery(HEADER_CYPHER, params, headFb, db);
  const found = parseHead(head.result);
  const name = found ? found.name || displayName(found.props, nodeKey) : nodeKey;
  const shown = found ? name : "";
  useEffect(() => onName(shown), [onName, shown]);

  return (
    <>
      <Link href={`/node?db=${db}`} className="inline-flex items-center gap-1.5 rounded-sm text-body-s text-ink-3 transition-colors hover:text-snow">
        <ArrowLeftIcon aria-hidden className="size-4" />All nodes
      </Link>
      <DataNote
        what="Everything the graph knows about one node: what it is, what it links to, which routes pass through it, and the file lines behind each fact."
        supports={["acme", "repos"]}
      />

      {head.result === null ? (
        <section className="surface rounded-lg p-6" aria-label="This node">
          {head.status === "offline" ? <Unreachable db={db} error={head.error} rerun={head.rerun} /> : <Waiting lines={4} />}
        </section>
      ) : !found ? (
        <NotFound nodeKey={nodeKey} db={db} />
      ) : (
        <>
          <Header nodeKey={nodeKey} db={db} head={found} name={name} state={head} />
          <QueryPanel
            title="Neighbourhood" db={db} cypher={GROUPS_CYPHER} params={{ key: nodeKey, per_type: 24 }}
            fallback={db === "acme" ? groupsFallback(data, nodeKey) : null}
            question="What is this node directly connected to? It sits in the centre; its neighbours ring it, grouped by kind of relationship."
          >
            {(r) => <Neighbourhood groups={parseGroups(r.columns, r.rows)} name={name} db={db} />}
          </QueryPanel>
          <QueryPanel
            title="Relationships" db={db} cypher={GROUPS_CYPHER} params={{ key: nodeKey, per_type: 50 }}
            fallback={db === "acme" ? groupsFallback(data, nodeKey) : null}
            question="Every relationship in and out, grouped by type, with what each type means."
          >
            {(r) => <Relationships groups={parseGroups(r.columns, r.rows)} db={db} />}
          </QueryPanel>
          <div className="grid gap-6 lg:grid-cols-3">
            <QueryPanel
              title="Routes through this node" className="lg:col-span-2" db={db} cypher={routesCypher(db)} params={params}
              fallback={db === "acme" ? routesFallback(data, nodeKey) : null}
              question="A route is a chain of steps, called hops, from a foothold (where an attacker could start) to a crown jewel (production data to protect). Which routes start here, end here or pass through?"
            >
              {(r) => <Routes r={r} db={db} label={found.label} />}
            </QueryPanel>
            <QueryPanel
              title="If this node were removed" db={db} cypher={removalCypher(db)} params={params}
              fallback={db === "acme" ? removalFallback(data, nodeKey) : null}
              question="How many of all the routes would be gone without it?"
            >
              {(r) => <Removal r={r} db={db} label={found.label} />}
            </QueryPanel>
          </div>
          {found.label !== "Evidence" && (
            <QueryPanel
              title="Evidence" db={db} cypher={EVIDENCE_CYPHER} params={params}
              fallback={db === "acme" ? evidenceFallback(data, nodeKey) : null}
              question="Which file lines was each fact about this node read from? Nothing in the graph is guessed: every relationship points to the line it came from."
            >
              {(r) => <EvidenceList r={r} db={db} />}
            </QueryPanel>
          )}
        </>
      )}
    </>
  );
}

// -----------------------------------------------------------------------------------------------------------------

function NotFound({ nodeKey, db }: { nodeKey: string; db: Database }) {
  const other: Database = db === "acme" ? "repos" : "acme";
  const check = useLiveQuery(EXISTS_CYPHER, { key: nodeKey }, null, other);
  const there = check.result ? asObjects(check.result)[0] : undefined;
  const [, navigate] = useLocation();
  const go = () => { setWorkspace(other); navigate(nodeHref(nodeKey, other)); };
  const otherName = graphPhrase(other);
  return (
    <section className="surface space-y-4 rounded-lg p-6" aria-labelledby="not-found">
      <h1 id="not-found" className="font-display text-display-m text-snow">Not found in this graph</h1>
      <p className="text-body-m text-ink-2">
        No node in {graphPhrase(db)} has the key <code className="font-mono text-code text-snow wrap-anywhere">{nodeKey}</code>.
        Keys are exact, including case.
      </p>
      <p className="text-body-m text-ink-2" aria-live="polite">
        {check.status === "loading" && `Looking in ${otherName}…`}
        {check.status === "live" && there && <>It is in {otherName}: <span className="text-snow">{str(there.name)}</span>, {kindOf(str(there.label)).noun}.</>}
        {check.status === "live" && !there && `It is not in ${otherName} either.`}
        {check.status === "offline" && `Could not check ${otherName}: the live graph did not answer.`}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={go}>{there ? "Open it in" : "Look in"} {otherName}<ArrowRightIcon data-icon="inline-end" /></Button>
        <Link href={`/node?db=${db}`} className={buttonVariants({ variant: "outline" })}>Browse every node</Link>
      </div>
    </section>
  );
}

// -----------------------------------------------------------------------------------------------------------------

function Header({ nodeKey, db, head, name, state }: { nodeKey: string; db: Database; head: Head; name: string; state: ReturnType<typeof useLiveQuery> }) {
  const { label, props } = head;
  const kind = kindOf(label);
  const { short, long } = splitProps(props);
  const shas = useRepoShas(db);
  const verdict = label === "Finding" ? str(props.verdict as Cell) : "";
  const repo = typeof props.repo === "string" && props.repo.includes("/") ? props.repo : null;
  const file = label === "Evidence" && typeof props.file === "string" ? props.file : null;
  const onGithub = file && db === "repos" ? repoOfFile(file, shas.size ? shas.keys() : [file.split("/").slice(0, 2).join("/")]) : null;

  const links: { href: string; text: string; external?: boolean }[] = [];
  if (db === "acme" && label === "Finding") links.push({ href: `/explore?route=${encodeURIComponent(nodeKey)}`, text: "Walk this route in the explorer" });
  if (db === "acme" && ROUTE_LABELS.has(label)) links.push({ href: `/explore?node=${encodeURIComponent(nodeKey)}`, text: "See it in the route explorer" });
  if (db === "repos" && repo) links.push({ href: `/repos/${encodeURIComponent(repo.split("/")[1])}`, text: `Open the scan of ${repo.split("/")[1]}` });
  if (file) links.push({ href: nodeHref(file, db), text: "Open the file's node" });
  if (onGithub) links.push({ href: lineUrl(onGithub.repo, shas.get(onGithub.repo) ?? "", onGithub.path, Number(props.line) || null), text: "Open the line on GitHub", external: true });

  return (
    <StatePanel headless title="This node" cypher={HEADER_CYPHER} params={{ key: nodeKey }} state={state} rerun={state.rerun}>
      {state.status === "offline" && <SavedCopyNote />}
      <div className="space-y-6">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <KindChip label={label} />
            {props.foothold === true && <VerdictChip verdict="reachable">Foothold</VerdictChip>}
            {props.crown_jewel === true && <VerdictChip verdict="reachable">Crown jewel</VerdictChip>}
            {verdict && <VerdictChip verdict={verdictTone(verdict)}>{verdict}</VerdictChip>}
          </div>
          <h1 className="font-display text-display-m text-snow wrap-anywhere">{name}</h1>
          {name !== nodeKey && <p className="font-mono text-code text-ink-3 wrap-anywhere"><span className="sr-only">Key: </span>{nodeKey}</p>}
        </div>

        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-start">
          <div className="space-y-2 rounded-md border border-line bg-canvas/40 px-4 py-3">
            <p className="label text-ink-3">What {kind.noun} is</p>
            <p className="text-body-m text-ink-2">{kind.what}</p>
            {props.foothold === true && <p className="text-body-m text-ink-2">This one is a <span className="text-snow">foothold</span>: an attacker who controls it is already inside, so routes start here.</p>}
            {props.crown_jewel === true && <p className="text-body-m text-ink-2">This one is a <span className="text-snow">crown jewel</span>: data or power the scan protects, so routes end here.</p>}
            {verdict === "reachable" && <p className="text-body-m text-ink-2"><span className="text-snow">Reachable</span>: the scan could confirm every hop of this route.</p>}
            {verdict === "unknown" && <p className="text-body-m text-ink-2"><span className="text-snow">Unknown</span>: at least one hop depends on something the scan could not decide, such as whether a coding agent follows injected text.</p>}
          </div>
          <dl className="grid grid-cols-3 gap-6 md:min-w-64">
            {([["Relationships", head.relationships], ["Out", head.outgoing], ["In", head.incoming]] as const).map(([k, v]) => (
              <div key={k}>
                <dd className="font-display text-stat text-snow tabular-nums">{v}</dd>
                <dt className="mt-1 text-body-s text-ink-3">{k}</dt>
              </div>
            ))}
          </dl>
        </div>

        {links.length > 0 && (
          <ul className="flex flex-wrap gap-x-5 gap-y-2 text-body-s">
            {links.map((l) => (
              <li key={l.href}>
                {l.external ? (
                  <a href={l.href} target="_blank" rel="noreferrer" className={cn(linkCls, "inline-flex items-center gap-1")}>{l.text}<ExternalLinkIcon aria-hidden className="size-3.5" /></a>
                ) : <Link href={l.href} className={linkCls}>{l.text}</Link>}
              </li>
            ))}
          </ul>
        )}

        <Properties short={short} long={long} />
      </div>
    </StatePanel>
  );
}

function Properties({ short, long }: ReturnType<typeof splitProps>) {
  if (!short.length && !long.length) return <p className="text-body-s text-ink-3">This node has no properties beyond its key.</p>;
  return (
    <div className="space-y-3">
      <h2 className="text-heading-s text-snow">What the graph stores on it</h2>
      {short.length > 0 && (
        <dl className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-[minmax(0,13rem)_minmax(0,1fr)]">
          {short.map((p) => (
            <div key={p.name} className="contents">
              <dt className="pt-1 font-mono text-code text-ink-3 wrap-anywhere sm:pt-0.5">{p.name}</dt>
              <dd className="text-body-s text-ink-2 wrap-anywhere">{p.text}</dd>
            </div>
          ))}
        </dl>
      )}
      {long.length > 0 && (
        <div className="space-y-2">
          <p className="text-body-s text-ink-3">{long.length === 1 ? "One long value is" : `${long.length} long values are`} folded away. Open one to read it.</p>
          {long.map((p) => (
            <details key={p.name} className="group rounded-md border border-line">
              <summary className="flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-body-s text-ink-2 hover:text-snow">
                <span className="font-mono text-code">{p.name}</span>
                <span className="label text-ink-3">{p.text.length.toLocaleString("en")} characters</span>
              </summary>
              <div className="max-h-96 overflow-auto border-t border-line">
                {p.json || p.name === "diff" || p.name === "patch" ? (
                  <CodeBlock code={p.text} lang={p.json ? "json" : "diff"} className="rounded-none border-0" />
                ) : (
                  <p className="px-3 py-2 text-body-s whitespace-pre-wrap text-ink-2 wrap-anywhere">{p.text}</p>
                )}
              </div>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}

// -----------------------------------------------------------------------------------------------------------------

const FIRST = 6;

function Relationships({ groups, db }: { groups: RelGroup[]; db: Database }) {
  if (!groups.length) return <p className="text-body-s text-ink-3">No relationship runs into or out of this node.</p>;
  return (
    <div className="gap-x-8 md:columns-2 xl:columns-3">
      {groups.map((g) => <Group key={`${g.type}:${g.out}`} g={g} db={db} />)}
    </div>
  );
}

function Group({ g, db }: { g: RelGroup; db: Database }) {
  const [all, setAll] = useState(false);
  const m = relMeaning(g.type);
  const shown = all ? g.neighbours : g.neighbours.slice(0, FIRST);
  return (
    <div className="mb-6 break-inside-avoid space-y-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-heading-s text-snow">{relPhrase(g.type, g.out)}</h3>
        <span className="font-display text-heading-s text-ink-2 tabular-nums">{g.total}</span>
      </div>
      <p className="text-body-s text-ink-3">{cap(m.meaning)}. <span className="font-mono text-code">{g.type}</span>, {g.out ? "out of this node" : "into this node"}.</p>
      <ul className="space-y-1">
        {shown.map((n, i) => (
          <li key={`${n.key}-${i}`} className="flex min-w-0 items-center gap-2">
            <KindChip label={n.label} />
            <Link href={nodeHref(n.key, db)} className="min-w-0 truncate text-body-s text-ink-2 underline decoration-transparent underline-offset-4 transition-colors hover:text-snow hover:decoration-line-hover" title={n.key}>
              {n.name}
            </Link>
            {n.verdict === "unknown" && <VerdictChip verdict="unknown" className="shrink-0">Unknown</VerdictChip>}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {g.neighbours.length > FIRST && (
          <button type="button" onClick={() => setAll((a) => !a)} aria-expanded={all} className="label rounded-sm text-ink-3 transition-colors hover:text-snow">
            {all ? "Show fewer" : `Show ${g.neighbours.length - FIRST} more`}
          </button>
        )}
        {g.total > g.neighbours.length && (
          <span className="text-body-s text-ink-3">{g.total - g.neighbours.length} more not listed. <Link href={`/console?db=${db}`} className={linkCls}>Query them</Link></span>
        )}
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------------------------------------------

function Routes({ r, db, label }: { r: LiveResult; db: Database; label: string }) {
  const rows = asObjects(r);
  if (!rows.length) {
    return (
      <p className="text-body-s text-ink-3">
        {ROUTE_LABELS.has(label)
          ? "No route uses this node. It is in the graph, but no chain of steps from a foothold to a crown jewel passes through it."
          : `No route passes through ${kindOf(label).noun}. Routes only pass through people, credentials, CI jobs, coding agents, tool servers, cloud identities and data; this node is a record about them.`}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      {label === "Finding" && <p className="text-body-s text-ink-2">This node is a route itself.</p>}
      <p className="text-body-s text-ink-3">
        <span className="text-ink-2">Reachable</span>: the scan confirmed every hop. <span className="text-ink-2">Unknown</span>: at least one hop it could not decide.
      </p>
      <ul className="divide-y divide-line/60">
        {rows.map((o) => {
          const repo = str(o.repo);
          const short = repo.includes("/") ? repo.split("/")[1] : "";
          const other = num(o.other_paths);
          return (
            <li key={str(o.route)} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2.5">
              <VerdictChip verdict={verdictTone(str(o.verdict))}>{str(o.verdict)}</VerdictChip>
              <span className="min-w-0 flex-1 basis-60 text-body-s text-ink-2">
                <Link href={nodeHref(str(o.foothold_key), db)} className="text-snow hover:underline hover:underline-offset-4">{str(o.foothold)}</Link>
                <span aria-label="reaches" className="px-1.5 text-ink-3">→</span>
                <Link href={nodeHref(str(o.jewel_key), db)} className="text-snow hover:underline hover:underline-offset-4">{str(o.jewel)}</Link>
                <span className="block text-ink-3">
                  {num(o.hops)} hops{other > 0 && ` · ${other} other ${other === 1 ? "path" : "paths"} to the same place`}{short && ` · in ${short}`}
                </span>
              </span>
              {db === "acme" ? (
                <Link href={`/explore?route=${encodeURIComponent(str(o.route))}`} className={cn(linkCls, "shrink-0 text-body-s")}>Walk {str(o.route)}</Link>
              ) : short ? (
                <Link href={`/repos/${encodeURIComponent(short)}`} className={cn(linkCls, "shrink-0 text-body-s")}>Open the repository</Link>
              ) : <span className="shrink-0 font-mono text-code text-ink-3">{str(o.route)}</span>}
            </li>
          );
        })}
      </ul>
      {rows.length >= 50 && <p className="text-body-s text-ink-3">The first 50 routes are shown.</p>}
    </div>
  );
}

function Removal({ r, db, label }: { r: LiveResult; db: Database; label: string }) {
  const o = asObjects(r)[0] ?? {};
  const total = num(o.total), through = num(o.through), certain = num(o.certain);
  const maybe = Math.max(0, through - certain);
  if (label === "Finding") {
    return (
      <p className="text-body-s text-ink-2">
        This node is a route, not a step on one. Deleting the record would not change who can reach what. To close the route,
        cut one of the steps it passes through: the fixes listed under Relationships do that.
      </p>
    );
  }
  if (!through) {
    return (
      <div className="space-y-2">
        <p className="font-display text-stat text-snow">0 <span className="text-heading-m text-ink-3">of {total}</span></p>
        <p className="text-body-s text-ink-2">Removing it would close no route: none of the {total} routes in this graph passes through it.</p>
      </div>
    );
  }
  const pct = (n: number) => `${total ? (n / total) * 100 : 0}%`;
  return (
    <div className="space-y-4">
      <div>
        <p className="font-display text-stat text-rope tabular-nums">{through} <span className="text-heading-m text-ink-3">of {total}</span></p>
        <p className="mt-1 text-body-s text-ink-3">routes start, end or pass through it.</p>
      </div>
      <div className="flex h-2 overflow-hidden rounded-xs bg-lift" role="img" aria-label={`${certain} routes would close for certain, ${maybe} might stay open, ${total - through} do not use it`}>
        <div className="h-full bg-rope" style={{ width: pct(certain) }} />
        <div className="h-full bg-rope/40" style={{ width: pct(maybe) }} />
      </div>
      <ul className="space-y-2 text-body-s text-ink-2">
        <li><span className="font-display text-heading-s text-snow">{certain}</span> would close for certain: they start or end here, or have no other way past it.</li>
        {maybe > 0 && (
          <li>
            <span className="font-display text-heading-s text-snow">{maybe}</span>{" "}
            {db === "repos"
              ? "would stay open: they reach the same place through another CI job."
              : "might stay open: the scan also found another path for them. Rescanning a copy without this node decides."}
          </li>
        )}
      </ul>
      <p className="text-body-s text-ink-3">
        A node many routes pass through is a <span className="text-ink-2">choke point</span>: one change there closes many routes at
        once. Removing a node can also break an <span className="text-ink-2">intended flow</span>, access the business needs, so a
        fix is always tested on a copy first{db === "acme" ? <>. See the <Link href="/plan" className={linkCls}>fix plan</Link>.</> : "."}
      </p>
    </div>
  );
}

// -----------------------------------------------------------------------------------------------------------------

function EvidenceList({ r, db }: { r: LiveResult; db: Database }) {
  const shas = useRepoShas(db);
  const rows = useMemo(() => {
    const seen = new Set<string>();
    return asObjects(r)
      .filter((o) => {
        const id = `${str(o.key)}\u0000${str(o.fact)}\u0000${str(o.other_key)}`;
        if (seen.has(id)) return false;
        seen.add(id);
        return true;
      })
      .sort((a, b) => str(a.file).localeCompare(str(b.file)) || num(a.line) - num(b.line));
  }, [r]);
  if (!rows.length) return <p className="text-body-s text-ink-3">No file line is attached to this node or to the facts that touch it.</p>;
  const shown = rows.slice(0, 40);
  return (
    <div className="space-y-3">
      <ul className="divide-y divide-line/60">
        {shown.map((o, i) => {
          const file = str(o.file), line = num(o.line);
          const gh = db === "repos" ? repoOfFile(file, shas.size ? shas.keys() : [file.split("/").slice(0, 2).join("/")]) : null;
          const fact = str(o.fact);
          const verb = fact ? relMeaning(fact).verb : "";
          const other = o.other_key ? <Link href={nodeHref(str(o.other_key), db)} className="text-snow hover:underline hover:underline-offset-4">{str(o.other)}</Link> : null;
          return (
            <li key={`${str(o.key)}-${i}`} className="space-y-1.5 py-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Link href={nodeHref(file, db)} className="min-w-0 font-mono text-code text-ink-2 wrap-anywhere hover:text-snow" title="Open the file's node">
                  {file}{line ? `:${line}` : ""}
                </Link>
                {gh && (
                  <a href={lineUrl(gh.repo, shas.get(gh.repo) ?? "", gh.path, line || null)} target="_blank" rel="noreferrer" className={cn(linkCls, "inline-flex items-center gap-1 text-body-s")}>
                    On GitHub<ExternalLinkIcon aria-hidden className="size-3.5" />
                  </a>
                )}
              </div>
              <p className="rounded-sm bg-canvas/60 px-2.5 py-1.5 font-mono text-code text-ink-2 wrap-anywhere">{str(o.excerpt)}</p>
              {fact && (
                <p className="text-body-s text-ink-3">
                  Backs the fact: {o.out === true ? <>this node <span className="text-ink-2">{verb}</span> {other}</> : <>{other} <span className="text-ink-2">{verb}</span> this node</>}.
                </p>
              )}
            </li>
          );
        })}
      </ul>
      {rows.length > shown.length && <p className="text-body-s text-ink-3">{rows.length - shown.length} more lines not shown.</p>}
    </div>
  );
}
