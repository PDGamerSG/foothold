import { SearchIcon } from "lucide-react";
import { useSessionState } from "@/lib/useSessionState";
import { useEffect, useMemo, useState } from "react";
import { Link } from "wouter";
import { DataNote } from "@/components/DataNote";
import { Kicker } from "@/components/Kicker";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useSite } from "@/lib/DataProvider";
import type { Database } from "@/lib/live";
import { graphPhrase, kindOf, labelsFallback, listFallback, nodeHref } from "@/lib/node";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { LABELS_CYPHER, LIST_CYPHER } from "./cypher";
import { asObjects, KindChip, num, QueryPanel, str, Unreachable, Waiting } from "./parts";
import { StatePanel } from "./StatePanel";

const LIMIT = 60;

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** /node: every keyed node in the store, searchable, filtered by kind, busiest first. */
export function NodeList({ db }: { db: Database }) {
  const { data } = useSite();
  const [text, setText] = useSessionState(`node.${db}.search`, "");
  const [label, setLabel] = useSessionState(`node.${db}.label`, "");
  const q = useDebounced(text.trim().toLowerCase(), 250);
  const labelsFb = useMemo(() => (db === "acme" ? labelsFallback(data) : null), [data, db]);
  const labels = useLiveQuery(LABELS_CYPHER, {}, labelsFb, db);
  const kinds = labels.result ? asObjects(labels.result).map((o) => ({ label: str(o.label), nodes: num(o.nodes) })) : [];
  const total = kinds.reduce((n, k) => n + k.nodes, 0);
  const listFb = useMemo(() => (db === "acme" ? listFallback(data, label, q, LIMIT) : null), [data, db, label, q]);

  const controls = (
    <div className="space-y-3">
      <form role="search" onSubmit={(e) => e.preventDefault()} className="relative">
        <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
        <Input
          type="search" value={text} onChange={(e) => setText(e.target.value)} aria-label="Search nodes by name or key"
          placeholder="Search by name or key: priya, setup-uv, prod-api-exec, authz.json" className="h-10 pl-9 text-body-m"
        />
      </form>
      {kinds.length > 0 && (
        <ToggleGroup
          aria-label="Kind of node" value={[label || "all"]} spacing={1}
          onValueChange={(v) => { if (v[0] !== undefined) setLabel(v[0] === "all" ? "" : v[0]); }}
          className="w-full flex-wrap"
        >
          <ToggleGroupItem value="all" size="sm" className="px-2.5">All <span className="text-ink-3 tabular-nums">{total}</span></ToggleGroupItem>
          {kinds.map((k) => (
            <ToggleGroupItem key={k.label} value={k.label} size="sm" className="px-2.5" title={kindOf(k.label).what}>
              {kindOf(k.label).title} <span className="text-ink-3 tabular-nums">{k.nodes}</span>
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}
    </div>
  );

  return (
    <>
      <header className="max-w-3xl space-y-4">
        <Kicker label="Node lookup" />
        <h1 className="font-display text-display-m text-snow">Everything the graph knows about one thing.</h1>
        <p className="text-body-l text-ink-2">
          The graph is made of nodes and relationships. A node is one thing: a person, a key, a CI job, an AWS role, a storage
          bucket. A relationship is one fact that links two things, such as "this laptop holds this key". Pick a node to see what
          it is, what it links to, which routes to production data pass through it, and the file lines each fact was read from.
        </p>
      </header>

      <DataNote what="Every node in the graph, busiest first. Search by name or key, or pick a kind." supports={["acme", "repos"]} />

      <QueryPanel
        id="node-list" title="Nodes" db={db} cypher={LIST_CYPHER} params={{ label, q }} fallback={listFb} controls={controls}
        question="Which nodes have the most relationships? A node many facts meet at is often where routes meet too."
      >
        {(r) => {
          const rows = asObjects(r);
          if (!rows.length) {
            return (
              <p className="text-body-s text-ink-3">
                No node {label ? <>of the kind <span className="text-snow">{kindOf(label).title}</span> </> : null}
                {q ? <>matches <span className="text-snow">“{text.trim()}”</span> </> : null}in {graphPhrase(db)}.
                {" "}Try part of a name or key{label ? ", or pick All" : ""}.
              </p>
            );
          }
          return (
            <>
              <div className="flex items-baseline justify-between gap-4 border-b border-line pb-1.5">
                <span className="label text-ink-3">Node</span>
                <span className="label text-ink-3" title="Facts that link this node to another one, in either direction">Relationships</span>
              </div>
              <ol className="-mx-2 divide-y divide-line/60">
                {rows.map((o) => (
                  <li key={str(o.key)}>
                    <Link
                      href={nodeHref(str(o.key), db)}
                      className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 rounded-md px-2 py-2 transition-colors hover:bg-snow/[0.04]"
                    >
                      <span className="min-w-0">
                        <span className="flex min-w-0 items-center gap-2">
                          <KindChip label={str(o.label)} />
                          <span className="truncate text-body-m text-snow">{str(o.name)}</span>
                        </span>
                        {str(o.name) !== str(o.key) && <span className="mt-0.5 block truncate font-mono text-code text-ink-3">{str(o.key)}</span>}
                      </span>
                      <span className="font-display text-heading-m text-snow tabular-nums">{num(o.relationships)}</span>
                    </Link>
                  </li>
                ))}
              </ol>
              {rows.length >= LIMIT && (
                <p className="mt-3 text-body-s text-ink-3">
                  Showing the {LIMIT} with the most relationships. Search, or pick a kind, to find the others.
                </p>
              )}
            </>
          );
        }}
      </QueryPanel>

      <StatePanel
        title="Kinds of node" question="What each kind of node in this graph stands for, and how many there are. Select one to list only that kind."
        cypher={LABELS_CYPHER} state={labels} rerun={labels.rerun}
      >
        {kinds.length ? (
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {kinds.map((k) => (
              <li key={k.label}>
                <button
                  type="button" onClick={() => { setLabel(k.label); document.getElementById("node-list")?.scrollIntoView({ behavior: "smooth", block: "start" }); }}
                  aria-pressed={label === k.label}
                  className={cn(
                    "h-full w-full space-y-1 rounded-md border border-line px-3 py-2.5 text-left transition-colors hover:border-line-hover hover:bg-snow/[0.03]",
                    label === k.label && "border-rope/60",
                  )}
                >
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="text-heading-s text-snow">{kindOf(k.label).title}</span>
                    <span className="font-display text-heading-s text-ink-2 tabular-nums">{k.nodes}</span>
                  </span>
                  <span className="block text-body-s text-ink-3">{kindOf(k.label).what}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : labels.status === "offline" ? <Unreachable db={db} error={labels.error} rerun={labels.rerun} /> : <Waiting />}
      </StatePanel>
    </>
  );
}
