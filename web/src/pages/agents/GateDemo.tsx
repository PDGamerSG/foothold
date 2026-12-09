import { PlayIcon, RotateCcwIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { VerdictChip } from "@/components/VerdictChip";
import { WaitStatus } from "@/components/WaitStatus";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  AGENT_IDS, AGENTS, agentReason, answerSummary, checkAgentEdit, decisionView, editFromPatch, GATE_PRESETS, gateCommand, gateConfig,
  hookEvent, hookOutput, printConfigCommand, recordedAnswer, regressionsOf, type AgentEdit, type AgentId, type GateAnswer,
} from "@/lib/agents";
import { CheckError, loadScenarios, type CheckChange, type Scenario } from "@/lib/check";
import { useSite } from "@/lib/DataProvider";
import { formatMs } from "@/lib/live";
import { cn } from "@/lib/utils";
import { CopyableCode } from "./CopyButton";

type Run =
  | { status: "idle" }
  | { status: "running" }
  | { status: "done"; answer: GateAnswer; note?: string }
  | { status: "error"; message: string; down: boolean };

const TONE = {
  rope: { box: "border-rope/40 bg-rope-tint/50", word: "text-rope" },
  chalk: { box: "border-chalk/40 bg-chalk-tint/50", word: "text-chalk" },
  lichen: { box: "border-lichen/30 bg-lichen-tint/50", word: "text-lichen" },
} as const;

/** One agent at a time: the demo's hook event and answer, and the setup snippets, follow this choice. */
export function AgentTabs({ agent, onChange, label }: { agent: AgentId; onChange: (a: AgentId) => void; label: string }) {
  return (
    <div className="max-w-full overflow-x-auto">
      <Tabs value={agent} onValueChange={(v) => onChange(v as AgentId)}>
        <TabsList variant="line" className="flex-wrap gap-x-4 gap-y-2 group-data-horizontal/tabs:h-auto" aria-label={label}>
          {AGENT_IDS.map((a) => <TabsTrigger key={a} value={a}>{AGENTS[a].label}</TabsTrigger>)}
        </TabsList>
      </Tabs>
    </div>
  );
}

/** The three answers the check can give, in plain words. */
export function GateExplainer() {
  const answers: [string, keyof typeof TONE, string][] = [
    ["Deny", "rope", "The edit opens a new route to a crown jewel, makes an existing route stronger, or breaks an intended flow. The agent does not save it and is told which routes and flows."],
    ["Ask", "chalk", "A person has to decide. The edit changes accepted risk (an agent may not accept its own risk), or leaves a file Foothold can no longer read."],
    ["Allow", "lichen", "Nothing gets worse. The check stays silent, and the agent's usual permission rules apply."],
  ];
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="space-y-4 text-body-m text-ink-2">
        <p>
          A coding agent edits files for you. A few of those files decide who can reach what: a GitHub Actions workflow, an AWS
          IAM policy, the list of MCP servers an agent starts. One careless line there can open a route to production data.
        </p>
        <ol className="list-decimal space-y-2 pl-5 marker:text-ink-3">
          <li>Before the agent saves a file, it runs a <em>hook</em>: a small program it calls before every edit. Here the hook is <code className="font-mono text-code text-snow">foothold gate</code>.</li>
          <li>If the file is one Foothold reads, the gate applies the edit to a copy, builds the graph again and compares every route before and after. Edits to other files pass without a check.</li>
          <li>It answers with one of three decisions, and the agent acts on it.</li>
        </ol>
      </div>
      <dl className="space-y-3">
        {answers.map(([word, tone, meaning]) => (
          <div key={word} className={cn("rounded-md border px-4 py-3", TONE[tone].box)}>
            <dt className={cn("text-heading-s", TONE[tone].word)}>{word}</dt>
            <dd className="mt-0.5 text-body-s text-ink-2">{meaning}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function ChangeRow({ c, regression, known }: { c: CheckChange; regression: boolean; known: boolean }) {
  const tone = c.kind === "closed" ? "fixed" : regression ? (c.verdict === "unknown" ? "unknown" : "reachable") : "neutral";
  return (
    <li className="space-y-1 rounded-md border border-line p-3">
      <div className="flex flex-wrap items-center gap-2">
        <VerdictChip verdict={tone}>{c.kind === "changed" && regression ? "stronger" : c.kind}</VerdictChip>
        {known
          ? <Link href={`/explore?route=${c.id}`} className="font-mono text-code text-ink-2 underline underline-offset-4 hover:text-snow">{c.id}</Link>
          : <span className="font-mono text-code text-ink-3">{c.id}</span>}
        <span className="text-body-s text-ink-3">{c.verdict}{c.reasons.length > 0 && `, ${c.reasons.join("; ")}`}</span>
      </div>
      <p className="text-body-s wrap-anywhere text-ink-2">
        {c.route.map((n, i) => (
          <span key={`${n}-${i}`}>{i > 0 && <span aria-hidden className="text-ink-3"> → </span>}<span className={i === 0 || i === c.route.length - 1 ? "text-snow" : undefined}>{n}</span></span>
        ))}
      </p>
    </li>
  );
}

function Changes({ answer }: { answer: GateAnswer }) {
  const { data } = useSite();
  const known = new Set(data.findings.map((f) => f.id));
  const flowText = new Map(data.flows.map((f) => [f.id, f.description]));
  const r = answer.result;
  const worse = new Set(regressionsOf(r).map((c) => c.id));
  const groups: [string, CheckChange[]][] = [["Routes opened", r.opened], ["Routes changed", r.changed], ["Routes closed", r.closed]];
  if (!answer.flows.length && groups.every(([, list]) => !list.length)) return null;
  return (
    <div className="space-y-4">
      <p className="text-body-s text-ink-3">
        A <span className="text-snow">route</span> is a chain of steps from a foothold to a crown jewel. The ones the edit touches, with
        the ones Foothold already knows linked to the explorer:
      </p>
      {answer.flows.length > 0 && (
        <section className="space-y-2">
          <h4 className="text-heading-s text-snow">Intended flows broken</h4>
          <ul className="space-y-2">
            {answer.flows.map((f) => (
              <li key={f.id} className="rounded-md border border-rope/30 p-3">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-code text-snow">{f.id}</span>
                  <span className="text-body-s text-ink-3">{f.before} → {f.after ?? "missing"}</span>
                </p>
                {flowText.get(f.id) && <p className="mt-1 text-body-s text-ink-2">{flowText.get(f.id)}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {groups.map(([title, list]) => list.length > 0 && (
        <section key={title} className="space-y-2">
          <h4 className="text-heading-s text-snow">{title}</h4>
          <ul className="space-y-2">{list.map((c) => <ChangeRow key={c.id} c={c} regression={worse.has(c.id)} known={known.has(c.id)} />)}</ul>
        </section>
      ))}
    </div>
  );
}

function AnswerView({ answer, note, edit, agent, setAgent }: {
  answer: GateAnswer; note?: string; edit: AgentEdit; agent: AgentId; setAgent: (a: AgentId) => void;
}) {
  const v = decisionView(answer.decision, agent);
  const out = hookOutput(agent, answer.decision, answer.reason);
  const event = JSON.stringify(hookEvent(agent, edit), null, 2);
  const printed = out ? JSON.stringify(out, null, 2) : "";
  const runIt = `uv run foothold gate fixtures/acme${agent === "claude" ? "" : ` --agent ${agent}`} < event.json`;
  const name = AGENTS[agent].label;
  return (
    <div className="animate-in space-y-6 fade-in duration-200 motion-reduce:animate-none" aria-live="polite">
      <div className={cn("rounded-lg border p-4", TONE[v.tone].box)}>
        <p className="label text-ink-3">Foothold's decision</p>
        <p className={cn("font-display text-[2rem] leading-tight", TONE[v.tone].word)}>{v.word}</p>
        <p className="mt-1 text-body-m text-snow">{answerSummary(answer)}</p>
        <p className="mt-1 text-body-s text-ink-2">{v.line}</p>
        <p className="mt-3 label text-ink-3">
          {answer.source === "live"
            ? `Checked just now by the hosted foothold api${answer.ms !== null ? ` in ${formatMs(answer.ms)}, round trip` : ""}: the edit was applied to a copy of the Acme files, the graph was built again and every route compared.`
            : `Recorded answer. The hosted check did not answer${note ? ` (${note.charAt(0).toLowerCase()}${note.slice(1).replace(/\.$/, "")})` : ""}, so this is the result recorded for this edit when the site was built, by the same scan code.`}
        </p>
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h4 className="text-heading-s text-snow">What the agent sends, and what it is told</h4>
          <AgentTabs agent={agent} onChange={setAgent} label="Agent shown in the check" />
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="min-w-0 space-y-2">
            <p className="text-body-s text-ink-3">The hook event {name} sends before the edit (the fields the check reads)</p>
            <CopyableCode code={event} lang="json" what="Hook event" className="max-h-80" />
            <p className="text-body-s text-ink-3">To run it yourself, save it as event.json in a Foothold checkout and run:</p>
            <CopyableCode code={runIt} lang="bash" what="Command" />
          </div>
          <div className="min-w-0 space-y-2">
            {out ? (
              <>
                <p className="text-body-s text-ink-3">The reason {name} reads</p>
                <pre className="max-h-64 overflow-auto rounded-md border border-line bg-canvas p-3.5 font-mono text-code whitespace-pre-wrap wrap-anywhere text-snow">
                  {agentReason(agent, answer.decision, answer.reason)}
                </pre>
                <p className="text-body-s text-ink-3">What the hook prints for it</p>
                <CopyableCode code={printed} lang="json" what="Hook answer" className="max-h-56" />
              </>
            ) : (
              <div className="space-y-1 rounded-md border border-line bg-canvas p-3.5">
                <p className="text-body-s text-snow">The hook prints nothing.</p>
                <p className="text-body-s text-ink-3">{name} goes on as it would without Foothold: its usual permission rules decide whether to save the edit.</p>
              </div>
            )}
          </div>
        </div>
      </div>

      <Changes answer={answer} />
    </div>
  );
}

/** One preset's edit, editable, and its check. Keyed by preset, so switching starts fresh. */
function EditRun({ scenario, preset, agent, setAgent }: {
  scenario: Scenario; preset: (typeof GATE_PRESETS)[number]; agent: AgentId; setAgent: (a: AgentId) => void;
}) {
  const base = useMemo(() => editFromPatch(scenario.patch), [scenario]);
  const [text, setText] = useState(base?.new_string ?? "");
  const [run, setRun] = useState<Run>({ status: "idle" });
  const ctl = useRef<AbortController | null>(null);
  useEffect(() => () => ctl.current?.abort(), []);
  if (!base) return <p className="text-body-s text-ink-3">This example cannot be shown as a single edit.</p>;
  const edit: AgentEdit = { ...base, new_string: text };
  const edited = text !== base.new_string;

  const go = async () => {
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setRun({ status: "running" });
    try {
      const answer = await checkAgentEdit(edit, { signal: c.signal });
      if (!c.signal.aborted) setRun({ status: "done", answer });
    } catch (e) {
      if (c.signal.aborted) return;
      const err = e instanceof CheckError ? e : new CheckError(String(e), 0);
      const down = err.status === 0 || err.status === 429 || err.status >= 500;
      if (down && !edited) setRun({ status: "done", answer: recordedAnswer(scenario), note: err.message });
      else setRun({ status: "error", message: err.message, down });
    }
  };
  const cancel = () => { ctl.current?.abort(); setRun({ status: "idle" }); };
  const change = (t: string) => { setText(t); if (run.status !== "running") setRun({ status: "idle" }); };

  return (
    <div className="space-y-5">
      <p className="max-w-3xl text-body-m text-ink-2">{preset.task}</p>
      <div className="space-y-1">
        <p className="label text-ink-3">The file the agent is about to change</p>
        <p className="font-mono text-code wrap-anywhere text-snow">{base.file}</p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="min-w-0 space-y-1.5">
          <p className="text-body-s text-ink-3">Replace this</p>
          <pre className="max-h-64 overflow-auto rounded-md border border-line bg-canvas p-3 font-mono text-code text-ink-2 lg:h-64">{base.old_string}</pre>
        </div>
        <div className="min-w-0 space-y-1.5">
          <label htmlFor="agent-edit" className="block text-body-s text-ink-3">With this (you can change it)</label>
          <Textarea
            id="agent-edit" value={text} onChange={(e) => change(e.target.value)} spellCheck={false} wrap="off"
            className="h-64 resize-y overflow-auto font-mono text-code md:text-code"
          />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="lg" onClick={go} disabled={run.status === "running"}>
          <PlayIcon data-icon="inline-start" />Run the check
        </Button>
        <Button variant="outline" onClick={() => change(base.new_string)} disabled={!edited || run.status === "running"}>
          <RotateCcwIcon data-icon="inline-start" />Undo my changes
        </Button>
      </div>
      <p className="max-w-3xl text-body-s text-ink-3">{preset.hint}</p>
      {run.status === "running" && <WaitStatus label="Applying the edit to a copy of the Acme files and scanning both" min={1} max={10} onCancel={cancel} />}
      {run.status === "error" && (
        <div className="space-y-3 rounded-lg border border-line bg-raised p-4" role="alert">
          <p className="text-body-s text-snow">{run.message}</p>
          {run.down && (
            <>
              <p className="text-body-s text-ink-3">
                Your edit was not checked. A recorded answer exists only for the edit as given: press Undo my changes and run it again.
                Or run the same check on your machine, from a Foothold checkout, with the hook event below saved as event.json:
              </p>
              <CopyableCode lang="bash" what="Command" code={`uv run foothold gate fixtures/acme${agent === "claude" ? "" : ` --agent ${agent}`} < event.json`} />
              <CopyableCode lang="json" what="Hook event" code={JSON.stringify(hookEvent(agent, edit), null, 2)} className="max-h-60" />
            </>
          )}
        </div>
      )}
      {run.status === "done" && <AnswerView answer={run.answer} note={run.note} edit={edit} agent={agent} setAgent={setAgent} />}
    </div>
  );
}

/** Pick an edit, change it if you like, and see the decision the agent would get. */
export function GateDemo({ agent, setAgent }: { agent: AgentId; setAgent: (a: AgentId) => void }) {
  const [scenarios, setScenarios] = useState<Scenario[] | null | "failed">(null);
  const [pick, setPick] = useState(GATE_PRESETS[0].scenario);
  useEffect(() => { loadScenarios().then(setScenarios, () => setScenarios("failed")); }, []);
  const preset = GATE_PRESETS.find((p) => p.scenario === pick) ?? GATE_PRESETS[0];
  const scenario = Array.isArray(scenarios) ? scenarios.find((s) => s.id === preset.scenario) ?? null : null;
  const tone = (expect: string) => (expect === "Safe" ? "fixed" : expect.startsWith("Breaks") ? "unknown" : "reachable");

  return (
    <div className="surface space-y-6 rounded-lg p-4 md:p-6">
      <div className="space-y-1">
        <h3 className="text-heading-m text-snow">Try it: an agent's edit, checked live</h3>
        <p className="text-body-s text-ink-3">
          Each edit below is one a coding agent could make to the Acme example. Pick one, change it if you like, and run the same
          check the hook runs.
        </p>
      </div>
      <div role="radiogroup" aria-label="Example edits" className="grid gap-2 sm:grid-cols-3">
        {GATE_PRESETS.map((p) => (
          <button
            key={p.scenario} type="button" role="radio" aria-checked={p.scenario === preset.scenario} onClick={() => setPick(p.scenario)}
            className={cn(
              "space-y-1.5 rounded-lg border px-3 py-2.5 text-left transition-[background-color,border-color,transform] duration-150 active:scale-[0.99] motion-reduce:scale-none!",
              p.scenario === preset.scenario ? "border-rope/50 bg-rope-tint/40" : "border-line bg-raised hover:border-line-hover",
            )}
          >
            <span className="block text-heading-s text-snow">{p.label}</span>
            <VerdictChip verdict={tone(p.expect)}>{`Expect: ${p.expect.toLowerCase()}`}</VerdictChip>
          </button>
        ))}
      </div>
      {scenarios === null && <p className="text-body-s text-ink-3">Loading the example edits…</p>}
      {scenarios === "failed" && <p className="text-body-s text-rope">The example edits could not be loaded. Reload the page to try again.</p>}
      {scenario && <EditRun key={scenario.id} scenario={scenario} preset={preset} agent={agent} setAgent={setAgent} />}
    </div>
  );
}

/** Where the hook goes for each agent, and the settings `foothold gate --print-config` writes. */
export function GateSetup({ agent, setAgent }: { agent: AgentId; setAgent: (a: AgentId) => void }) {
  const a = AGENTS[agent];
  const cmd = printConfigCommand(agent);
  const config = JSON.stringify(gateConfig(agent, gateCommand(agent, "/path/to/your-repo/infra/foothold")), null, 2);
  const facts: [string, string][] = [["Hook", a.hook], ["Edits it checks", a.edits], ["How it answers", a.answer]];
  return (
    <div className="surface space-y-5 rounded-lg p-4 md:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h3 className="text-heading-m text-snow">Set it up for your agent</h3>
        <AgentTabs agent={agent} onChange={setAgent} label="Agent to set up" />
      </div>
      <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-3">
        {facts.map(([k, v]) => (
          <div key={k} className="border-t border-line pt-2">
            <dt className="label text-ink-3">{k}</dt>
            <dd className="mt-0.5 text-body-s text-snow">{v}</dd>
          </div>
        ))}
      </dl>
      <ol className="space-y-5">
        <li className="space-y-2">
          <p className="text-body-s text-ink-2">
            1. In your repository, print the settings. <code className="font-mono text-code text-snow">infra/foothold</code> is the folder
            with your Foothold inputs (foothold.yml, identities.yml, the AWS exports); the command writes the full paths for your machine.
          </p>
          <CopyableCode code={cmd} lang="bash" what="Command" />
        </li>
        <li className="space-y-2">
          <p className="text-body-s text-ink-2">2. Add what it prints to <code className="font-mono text-code text-snow">{a.settings}</code>. It looks like this:</p>
          <CopyableCode code={config} lang="json" what="Hook settings" />
        </li>
      </ol>
      <p className="max-w-3xl text-body-s text-ink-3">
        The gate only reads files and never changes them. It checks edits to Foothold's inputs: foothold.yml, identities.yml, the AWS
        exports, the workflows and MCP configuration of the repositories it scans, and files under agents/.
        {agent === "codex" && " Codex runs hooks fail-open by default: if the hook crashes, the edit goes through."}
        {" "}Cursor and GitHub Copilot have pre-edit hooks too, but their documentation does not give the arguments of their file-edit
        tools, so Foothold refuses to guess them.
      </p>
    </div>
  );
}
