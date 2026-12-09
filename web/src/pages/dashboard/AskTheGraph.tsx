import { ArrowRightIcon, SearchIcon } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EXAMPLES, route, type Routed } from "@/lib/ask";
import { useSite } from "@/lib/DataProvider";
import { LivePanel } from "./LivePanel";
import { MiniTable } from "./marks";
import { named } from "./panels";

/** The answer to one routed question: the catalog query it matched, run live, with its Cypher. */
function Answer({ routed }: { routed: Routed }) {
  const { data } = useSite();
  const q = named(data, routed.query);
  if (!q) return null;
  const same = JSON.stringify(routed.params) === JSON.stringify(q.params) || Object.keys(q.params).length === 0;
  return (
    <LivePanel
      key={`${routed.query}:${JSON.stringify(routed.params)}`}
      title={`Answer: ${routed.why}`} question={`Matched to the named query ${routed.query}. ${q.question}`}
      cypher={q.cypher} params={routed.params} fallback={same ? q.fallback : null}
    >
      {(r) => <MiniTable columns={r.columns.filter((c) => c !== "key" && c !== "edge")} rows={r.rows.map((row) => row.filter((_, i) => r.columns[i] !== "key" && r.columns[i] !== "edge"))} limit={15} />}
    </LivePanel>
  );
}

/**
 * Ask the graph in plain words. Each question is matched to a reviewed Cypher query from the catalog, with
 * parameters taken from the names it mentions, and answered live by the hosted store.
 */
export function AskTheGraph() {
  const { data } = useSite();
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<Routed | null>(null);
  const ask = (q: string) => {
    setText(q);
    if (q.trim()) setAsked(route(q, data));
  };
  return (
    <section aria-labelledby="ask" className="space-y-4">
      <div className="space-y-1">
        <h2 id="ask" className="text-heading-m text-snow">Ask the graph</h2>
        <p className="text-body-s text-ink-3">
          Ask in plain words. Your question is matched to one of the reviewed Cypher queries below, with the names it mentions as
          parameters, and Relate answers it live. No language model is involved, so you always see exactly which query ran.
        </p>
      </div>
      <form
        className="flex flex-col gap-2 sm:flex-row"
        onSubmit={(e) => { e.preventDefault(); ask(text); }}
      >
        <div className="relative flex-1">
          <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
          <Input
            value={text} onChange={(e) => setText(e.target.value)} aria-label="Your question"
            placeholder="Who can reach db-password?" className="h-11 pl-9 text-body-m"
          />
        </div>
        <Button type="submit" size="lg" disabled={!text.trim()}>Ask<ArrowRightIcon data-icon="inline-end" /></Button>
      </form>
      <ul className="flex flex-wrap gap-1.5" aria-label="Example questions">
        {EXAMPLES.map((q) => (
          <li key={q}>
            <Button variant="secondary" size="xs" className="h-auto min-h-7 px-2.5 py-1 text-left text-body-s whitespace-normal" onClick={() => ask(q)}>{q}</Button>
          </li>
        ))}
      </ul>
      {asked?.caveat && (
        <p role="status" className="rounded-md border border-chalk/40 bg-chalk-tint px-3 py-2 text-body-s text-chalk">{asked.caveat}</p>
      )}
      {asked && <Answer routed={asked} />}
    </section>
  );
}
