import { ChevronDownIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { useSite } from "@/lib/DataProvider";
import { disagreements, rehearsalSummary, statusWords, type EvaluationData } from "@/lib/evaluation";
import { cn } from "@/lib/utils";
import { Section, SourceLink, Table, td } from "./parts";

function Mini({ value, label, tone = "snow" }: { value: number | string; label: string; tone?: "snow" | "rope" | "lichen" }) {
  return (
    <div className="min-w-0">
      <p className={cn("font-display text-heading-m", tone === "rope" ? "text-rope" : tone === "lichen" ? "text-lichen" : "text-snow")}>{value}</p>
      <p className="mt-1 text-body-s text-ink-3">{label}</p>
    </div>
  );
}

const SHOWN = 3;

/** Route ids as "foothold → crown jewel" links to the explorer, the first few by name and a count of the rest. */
function Routes({ ids, names, tone }: { ids: string[]; names: Map<string, string>; tone?: "rope" }) {
  if (!ids.length) return <span className="text-ink-3">none</span>;
  const rest = ids.slice(SHOWN);
  return (
    <ul className="space-y-0.5">
      {ids.slice(0, SHOWN).map((id) => (
        <li key={id}>
          <Link href={`/explore?route=${id}`} className={cn("hover:text-snow", tone === "rope" ? "text-rope" : "text-ink-2")} title={`Route ${id}: open it in the explorer`}>
            {names.get(id) ?? id}
          </Link>
        </li>
      ))}
      {rest.length > 0 && (
        <li className="text-ink-3" title={rest.map((id) => names.get(id) ?? id).join("\n")}>and {rest.length} more</li>
      )}
    </ul>
  );
}

/** Part 3: each fix's cut tried inside a Relate transaction and rolled back, compared with the full rescan. */
export function Rehearsals({ ev }: { ev: EvaluationData }) {
  const { data } = useSite();
  const names = new Map(data.findings.map((f) => [f.id, `${f.foothold.name} → ${f.jewel.name}`]));
  const r = ev.rehearsal;
  const s = rehearsalSummary(r.fixes);
  const rows = disagreements(r.fixes);
  const [open, setOpen] = useState(false);

  return (
    <Section
      id="rehearse" n={3} title="Fixes rehearsed in a transaction"
      intro={
        <>
          <p>
            Foothold proves a fix the slow way: it edits a copy of the input files and scans everything again (a rescan). As a
            second check, each fix was also tried in the graph alone. On a copy of the store, open a Relate transaction, delete
            the one relationship the fix says it cuts, count every route again, then roll the transaction back.
          </p>
          <p>
            Where the two disagree, the rescan is right. The disagreements are the reason Foothold never accepts a fix on a graph
            cut alone.
          </p>
        </>
      }
    >
      <div className="surface space-y-5 rounded-lg p-5">
        <div className="grid grid-cols-2 gap-6 md:grid-cols-4">
          <Mini value={s.total} label="fixes rehearsed, each in its own transaction" />
          <Mini value={`${s.agree} of ${s.total}`} label="agree with the rescan on which routes close" tone="lichen" />
          <Mini value={s.overclaim} label="over-claim: the cut closes a route the real edit leaves open" tone="rope" />
          <Mini value={s.editDoesMore} label="under-claim: the real edit closes more than the one fact" />
        </div>
        <p className="text-body-s text-ink-2">
          {s.rolledBack === s.total ? `All ${s.total} transactions rolled back` : `${s.rolledBack} of ${s.total} transactions rolled back`}
          {r.unchanged ? ", and the store file is byte for byte unchanged afterwards." : "; the store file changed, which should not happen."}
          {" "}An under-claim is harmless: removing one permission can end several escalations at once. An over-claim is the
          dangerous kind: trusting the cut would accept a fix that does not work.
        </p>

        <div className="space-y-2">
          <h3 className="text-heading-s text-snow">The {rows.length} disagreements</h3>
          <Table head={["Fix", "Fact deleted in the graph", "Routes the cut closes", "Routes the rescan closes"]} minWidth={860} caption="Fixes where the graph cut and the rescan disagree">
            {rows.map((d) => (
              <tr key={d.candidate} className="border-b border-line/60 last:border-0">
                <td className={`${td} max-w-80`}>
                  <p className="text-snow">{d.title}</p>
                  <p className="mt-0.5 text-ink-3">
                    Rescan: {statusWords(d.status)}
                    {d.graphOnly.length > 0 && <span className="text-rope"> · over-claim</span>}
                  </p>
                </td>
                <td className={`${td} text-ink-2`}>{d.cut.join("; ")}</td>
                <td className={td}><Routes ids={d.graphClosed} names={names} tone={d.graphOnly.length ? "rope" : undefined} /></td>
                <td className={td}><Routes ids={d.rescanClosed} names={names} /></td>
              </tr>
            ))}
          </Table>
          <p className="text-body-s text-ink-3">
            Measured when this page's data was exported, on a copy of the committed store (<SourceLink path="stores/acme.rl" />).
            The hosted store is read-only, so this part cannot run from your browser.
          </p>
        </div>

        <div>
          <button
            type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
          >
            <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
            {open ? "Hide how it runs" : "Show how it runs"}
          </button>
          {open && (
            <div className="mt-2 space-y-3">
              <p className="text-body-s text-ink-3">Inside the transaction, for each fix: delete the cut, then count the routes again.</p>
              <CodeBlock code={`${r.cypher.cut}\n\n${r.cypher.count}`} lang="cypher" />
              <p className="text-body-s text-ink-3">Run it yourself from a checkout (<SourceLink path="src/foothold/rehearse.py" />):</p>
              <CodeBlock code="uv run foothold rehearse stores/acme.rl -v" lang="bash" />
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}
