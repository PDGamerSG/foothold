import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import { buttonVariants } from "@/components/ui/button";
import { closesCount } from "@/lib/data";
import type { Finding, Fix, SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { capitalize, layerName, plural } from "@/lib/words";
import { fixOutcomes, firstEvidence, inputGroups, LAYER_MEANING, layerCounts, prVerdict, verbCounts, type StepId } from "./explain";

/** What happens in a step, and why it matters, in one sentence each. Shown above the graph picture. */
export function leadOf(step: StepId, data: SiteData, finding: Finding): { what: string; why: string } {
  const { stats } = data;
  switch (step) {
    case "read": return {
      what: "Foothold reads the configuration files a company already has. It needs no AWS account, no GitHub token and no API key.",
      why: "Each file on its own looks fine to whoever reviews it. The danger is in how they connect, so Foothold reads all of them together.",
    };
    case "graph": return {
      what: `Every person, credential, CI job, AWS role and data store becomes a node, and every permission an edge: ${stats.nodes} nodes and ${stats.edges} edges in one Relate graph.`,
      why: "In the picture, columns run from who starts (left) to the data (right). An edge points the way access flows.",
    };
    case "routes": return {
      what: `One graph query walks from every starting point (a "foothold") to every protected data store (a "crown jewel"). On Acme it finds ${stats.routes} attack paths, one per foothold and crown jewel${stats.all_routes ? ` and ${stats.all_routes} routes in all` : ""}: ${stats.reachable} reachable, ${stats.unknown} unknown.`,
      why: "No single review sees these routes, because each one crosses GitHub, AWS and identity settings. The graph sees all of them at once.",
    };
    case "fixes": return {
      what: `For this route Foothold writes ${finding.fixes.length} candidate fixes as real edits to a copy of the files, then scans the copy again from scratch.`,
      why: `A fix counts only if the route is gone and all ${stats.flows} intended flows still work, such as "the deploy job can still ship to prod-api". So the fix closes the hole without breaking the deploy.`,
    };
    case "gate": return {
      what: "In a pull request, the Foothold GitHub Action scans the branch and its base and compares them. Here a change widens iam:PassRole on the preview role back to every role.",
      why: "The check fails when a route opens or an intended flow breaks, and the comment names the best tested fix. The team learns before merge, not after a breach.",
    };
  }
}

function Command({ cmd }: { cmd: string }) {
  return (
    <div className="space-y-2">
      <p className="label text-ink-3">Run this step yourself</p>
      <CodeBlock code={cmd} lang="bash" />
    </div>
  );
}

/** "repos/acme-web/.github/workflows/preview.yml" → "acme-web/preview.yml": the repo and the file, which is what differs. */
const shortPath = (f: string) => f.replace(/^repos\//, "").replace(".github/workflows/", "");

function ReadStep({ data }: { data: SiteData }) {
  const groups = inputGroups(data);
  return (
    <div className="space-y-6">
      <ul className="grid gap-3 sm:grid-cols-2">
        {groups.map((g) => (
          <li key={g.kind} className="surface space-y-2 rounded-lg p-4">
            <p className="text-heading-s text-snow">{g.title}</p>
            <p className="text-body-s text-ink-3">{g.what}</p>
            <ul className="space-y-1 pt-1">
              {g.files.map((f) => (
                <li key={f.file} className="flex items-baseline justify-between gap-3 font-mono text-code">
                  <span className="min-w-0 truncate text-ink-2" title={f.file}>{shortPath(f.file)}</span>
                  <span className="shrink-0 text-ink-3">{f.facts} {plural(f.facts, "fact")}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      <Command cmd="uv run foothold scan fixtures/acme --out scans/acme.rl" />
    </div>
  );
}

function GraphStep({ data }: { data: SiteData }) {
  const layers = layerCounts(data);
  const verbs = verbCounts(data);
  return (
    <div className="space-y-6">
      <div className="grid gap-6 md:grid-cols-2">
        <div className="space-y-2">
          <p className="label text-ink-3">Nodes, by layer</p>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {layers.map((l) => (
              <li key={l.layer} className="flex items-baseline gap-3 px-3 py-2">
                <span className="w-6 shrink-0 text-right font-display text-heading-m text-snow">{l.count}</span>
                <span className="text-body-s"><span className="text-snow">{layerName(l.layer)}</span> <span className="text-ink-3">: {LAYER_MEANING[l.layer]}</span></span>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-2">
          <p className="label text-ink-3">Edges, by kind</p>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {verbs.map((v) => (
              <li key={v.verb} className="flex items-baseline gap-3 px-3 py-2">
                <span className="w-6 shrink-0 text-right font-display text-heading-m text-snow">{v.count}</span>
                <span className="text-body-s"><span className="text-snow">{capitalize(v.verb)}</span> <span className="text-ink-3">: {v.meaning}</span></span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

// The route walk the named queries use (foothold query --list), with each relationship type on its own line.
const ROUTE_QUERY = `// every route from a foothold to a crown jewel, up to 12 hops
MATCH p = ACYCLIC (s:Identity {foothold: true})
  -[:HOLDS|AUTHENTICATES_AS|CAN_RUN_CODE_IN|RUNS_ON
   |ASSUMES_VIA_OIDC|CAN_ASSUME|CAN_ESCALATE_TO|ALLOWED
   |CAN_INSTRUCT|RUNS_IN|CONNECTS_TO]->{1,12}
  (t:Resource {crown_jewel: true})
WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable')
RETURN s.name AS foothold, t.name AS crown_jewel, length(p) AS hops`;

function RoutesStep({ data, finding }: { data: SiteData; finding: Finding }) {
  return (
    <div className="space-y-6">
      <CodeBlock code={ROUTE_QUERY} lang="cypher" />
      <div className="space-y-3">
        <p className="label text-ink-3">The route drawn in red, hop by hop, with the file and line behind each hop</p>
        <ol className="space-y-2">
          {finding.hops.map((h, i) => {
            const ev = firstEvidence(data, h.evidence);
            return (
              <li key={h.id} className="flex gap-3 rounded-lg border border-line p-3">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-rope-tint font-display text-[0.875rem] text-rope ring-1 ring-rope/40 ring-inset">{i + 1}</span>
                <div className="min-w-0 space-y-1">
                  <p className="text-body-m text-snow">
                    {h.src.name} <span className="text-ink-3">{h.verb}</span> {h.dst.name}
                  </p>
                  {ev && (
                    <p className="font-mono text-code wrap-anywhere text-ink-3">
                      <span className="text-ink-2">{ev.file}:{ev.line}</span> {ev.excerpt}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>
      <p className="text-body-s text-ink-3">
        "Unknown" means the scan met an IAM condition it cannot decide. Foothold says unknown instead of guessing.
      </p>
      <Command cmd={`uv run foothold why scans/acme.rl ${finding.id}`} />
    </div>
  );
}

const OUTCOME_TEXT = {
  accepted: { chip: "fixed", label: "Closes the route, breaks nothing" },
  breaks: { chip: "reachable", label: "Closes the route, but breaks a flow the company needs" },
  "no-effect": { chip: "neutral", label: "Does not close the route" },
  other: { chip: "unknown", label: "Could not be tested" },
} as const;

function FixRow({ fix }: { fix: Fix }) {
  return (
    <li className="flex flex-col gap-1 py-2 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
      <span className="text-body-s text-ink-2">{fix.title}{fix.best && <VerdictChip verdict="fixed" className="ml-2">Best</VerdictChip>}</span>
      <span className="shrink-0 text-body-s text-ink-3">
        {fix.status === "accepted" ? `closes ${closesCount(fix)} ${plural(closesCount(fix), "route")}` : fix.broken_flows?.length ? `breaks ${fix.broken_flows.join(", ")}` : ""}
      </span>
    </li>
  );
}

function FixesStep({ finding }: { finding: Finding }) {
  const groups = fixOutcomes(finding);
  const best = groups.accepted.find((f) => f.best) ?? groups.accepted[0];
  return (
    <div className="space-y-6">
      <div className="space-y-4">
        {(["accepted", "breaks", "no-effect", "other"] as const).filter((k) => groups[k].length > 0).map((k) => (
          <div key={k} className="space-y-1">
            <div className="flex items-center gap-2">
              <VerdictChip verdict={OUTCOME_TEXT[k].chip}>{`${groups[k].length}`}</VerdictChip>
              <p className="text-heading-s text-snow">{OUTCOME_TEXT[k].label}</p>
            </div>
            <ul className="divide-y divide-line pl-1">
              {groups[k].map((fix) => <FixRow key={fix.candidate} fix={fix} />)}
            </ul>
          </div>
        ))}
      </div>
      {best?.diff && (
        <div className="space-y-2">
          <p className="label text-ink-3">The best fix, as a patch ({best.lines_changed} {plural(best.lines_changed ?? 0, "line")} changed). The red X in the picture marks the edge it cuts.</p>
          <CodeBlock code={best.diff} lang="diff" className="max-h-72" />
        </div>
      )}
      <Command cmd={`uv run foothold fix fixtures/acme ${finding.id}`} />
    </div>
  );
}

function GateStep({ data }: { data: SiteData }) {
  const pr = prVerdict(data);
  const plan = data.plan;
  return (
    <div className="space-y-6">
      {pr && (
        <div className="surface overflow-hidden rounded-lg">
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
            <p className="text-heading-s text-snow">Foothold: attack path changes</p>
            <VerdictChip verdict={pr.fails ? "reachable" : "fixed"}>{pr.fails ? "Check failed" : "Check passed"}</VerdictChip>
          </div>
          <div className="space-y-3 p-4">
            <p className="text-body-m text-ink-2">
              <span className="text-rope">{pr.opened} opened</span>, {pr.closed} closed, {pr.changed} changed, {pr.unchanged} unchanged.
            </p>
            <ul className="space-y-2">
              {pr.rows.filter((r) => r.kind === "opened").map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline gap-x-2 text-body-s">
                  <VerdictChip verdict="reachable">Opened</VerdictChip>
                  <span className="text-snow">{r.foothold}</span>
                  <span className="text-ink-3">reaches</span>
                  <span className="text-snow">{r.jewel}</span>
                  <span className="font-mono text-code text-ink-3">{r.id}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {plan && (
        <p className="text-body-m text-ink-2">
          For the whole company, the plan picks tested patches greedily, the one that closes the most first: {plan.steps.length} patches close {plan.closed.length} of {data.stats.routes} routes with {plan.broken_flows.length} intended flows broken, checked again as one change.
          {plan.uncovered.length > 0 && ` The ${plural(plan.uncovered.length, "route")} left ${plan.uncovered.length === 1 ? "is" : "are"} accepted risk with an owner and an expiry date.`}
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <Link href="/plan" className={buttonVariants({ variant: "outline", size: "sm" })}>Open the plan</Link>
      </div>
      <Command cmd="uv run foothold diff before/ after/ --markdown --fail-on-new" />
    </div>
  );
}

export function StepPanel({ step, data, finding, className }: { step: StepId; data: SiteData; finding: Finding; className?: string }) {
  return (
    <div className={cn("animate-in fade-in duration-200 motion-reduce:animate-none", className)} key={step}>
      {step === "read" && <ReadStep data={data} />}
      {step === "graph" && <GraphStep data={data} />}
      {step === "routes" && <RoutesStep data={data} finding={finding} />}
      {step === "fixes" && <FixesStep finding={finding} />}
      {step === "gate" && <GateStep data={data} />}
    </div>
  );
}
