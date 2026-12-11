import { ChevronDownIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { CodeBlock } from "@/components/CodeBlock";
import { loadPolicies, ordered, violationText, violations, type Policy } from "@/lib/policies";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { SourceChip } from "./LivePanel";

/** One policy: its statement runs live; no rows is a pass. */
function PolicyRow({ policy, onAnswer }: { policy: Policy; onAnswer: (id: string, failing: boolean | null) => void }) {
  const state = useLiveQuery(policy.cypher, {}, policy.fallback);
  const [open, setOpen] = useState(false);
  const applies = policy.status !== "not-applicable";
  const rows = state.result ? violations(state.result.columns, state.result.rows) : [];
  const failing = state.result ? rows.length > 0 : null;
  useEffect(() => onAnswer(policy.id, failing), [policy.id, failing, onAnswer]);
  return (
    <li className="border-b border-line py-3 last:border-b-0">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5">
        <div className="min-w-0 flex-1 space-y-1">
          <p className="flex flex-wrap items-center gap-2 text-body-s">
            <span
              className={cn(
                "label rounded-sm px-1.5 py-0.5",
                !applies ? "text-ink-3 ring-1 ring-line" : failing ? "bg-rope/15 text-rope ring-1 ring-rope/40" : "text-snow ring-1 ring-line",
              )}
            >
              {!applies ? "n/a" : failing === null ? "…" : failing ? `fail · ${rows.length}` : "pass"}
            </span>
            <span className="font-semibold text-snow">{policy.title}</span>
          </p>
          <p className="text-body-s text-ink-3">{policy.why}</p>
          <p className="label text-ink-3">
            <span className="font-mono">{policy.id}</span> · {policy.severity}
            {policy.refs.length > 0 && ` · ${policy.refs.join(" · ")}`}
          </p>
        </div>
        <SourceChip state={state} />
      </div>
      {failing && (
        <ul className="mt-2 space-y-0.5 border-l-2 border-rope/50 pl-3">
          {rows.slice(0, 5).map((v, i) => <li key={i} className="font-mono text-code text-ink-2 wrap-anywhere">{violationText(v)}</li>)}
          {rows.length > 5 && <li className="text-body-s text-ink-3">and {rows.length - 5} more</li>}
        </ul>
      )}
      <button
        type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="label mt-2 inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
      >
        <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
        {open ? "Hide the Cypher" : "Show the Cypher"}
      </button>
      {open && <CodeBlock code={policy.cypher} lang="cypher" className="mt-2" />}
    </li>
  );
}

/**
 * Guardrails: rules a team writes once as graph questions. Each is checked live on the hosted store here, and by
 * `foothold check` in CI, where a failing high-severity policy fails the pull request.
 */
export function Guardrails() {
  const [policies, setPolicies] = useState<Policy[] | null>(null);
  const [answers, setAnswers] = useState<Record<string, boolean | null>>({});
  useEffect(() => {
    loadPolicies().then((d) => setPolicies(d.policies)).catch(() => setPolicies([]));
  }, []);
  const [onAnswer] = useState(() => (id: string, failing: boolean | null) => setAnswers((a) => (a[id] === failing ? a : { ...a, [id]: failing })));
  if (!policies?.length) return null;
  const shown = ordered(policies.map((p) => ({ ...p, failing: answers[p.id] ?? p.status === "fail" })));
  const failing = shown.filter((p) => p.failing && p.status !== "not-applicable").length;
  return (
    <section className="surface rounded-lg" aria-labelledby="guardrails">
      <header className="space-y-1 border-b border-line px-4 py-3">
        <h3 id="guardrails" className="flex items-center gap-2 text-heading-s text-snow">
          <span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />Guardrails
        </h3>
        <p className="text-body-s text-ink-3">
          Rules written once as graph questions: each is one Cypher query, and every row it returns breaks the rule.{" "}
          <span className="text-snow">{failing} of {shown.length}</span> fail on Acme. The same queries run in CI with{" "}
          <span className="font-mono">foothold check</span>, and a team adds its own under <span className="font-mono">policies:</span> in foothold.yml.
        </p>
      </header>
      <ul className="px-4">
        {shown.map((p) => <PolicyRow key={p.id} policy={p} onAnswer={onAnswer} />)}
      </ul>
    </section>
  );
}
