// What the stage shows in each scene of the demo. A scene draws itself from `t`, how far into it the player is
// (0 to 1), so pausing, scrubbing and reduced motion (t = 1) all show a coherent frame.
import NumberFlow from "@number-flow/react";
import {
  ArrowRightIcon, BotIcon, CheckIcon, FileCode2Icon, GitMergeIcon, GitPullRequestArrowIcon, ShieldAlertIcon, TerminalIcon, XIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import type { Scenario } from "@/lib/check";
import { bestFix, closesCount, cutOf, routeKeys } from "@/lib/data";
import type { Finding, SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { layerName, plural } from "@/lib/words";
import { FlatView } from "@/pages/explore/FlatView";
import { example, fixOutcomes, inputGroups, layerCounts } from "@/pages/how/explain";
import { revealed, type SceneId } from "./script";

/** Who reviews each kind of hop: the point of the first scene is that these are different people. */
export const OWNER: Record<string, string> = {
  "identity>identity": "Identity list",
  "identity>ci": "GitHub settings",
  "identity>agent": "AI agent setup",
  "agent>ci": "AI agent setup",
  "ci>cloud": "OIDC trust policy",
  "cloud>cloud": "IAM policy",
  "cloud>data": "Data access",
  "identity>cloud": "IAM users",
};

/** The route query in src/foothold/paths.py, with the relationship list shortened to fit the stage. */
const ROUTE_CYPHER = `MATCH p = ACYCLIC
  (s:Identity {foothold: true})
  -[:HOLDS|CAN_RUN_CODE_IN|
    ASSUMES_VIA_OIDC|CAN_ESCALATE_TO|
    ALLOWED|…]->{1,12}
  (t:Resource {crown_jewel: true})
RETURN nodes(p), relationships(p)`;

/** Fades and lifts an item in once `on` turns true. Under reduced motion the player passes t = 1, so all are on. */
function In({ on, children, className, as: Tag = "div" }: { on: boolean; children: ReactNode; className?: string; as?: "div" | "li" }) {
  return (
    <Tag
      className={cn(
        "transition-[opacity,translate] duration-500 ease-out motion-reduce:transition-none",
        on ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

function Title({ kicker, children }: { kicker: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-[17px] font-medium text-rope">{kicker}</p>
      <h2 className="font-display text-[46px] leading-[1.02] text-snow">{children}</h2>
    </div>
  );
}

function Graph({ data, finding, lit, cut, t }: { data: SiteData; finding: Finding | null; lit: boolean; cut: boolean; t: number }) {
  const route = finding && lit ? routeKeys(finding) : null;
  const edges = finding && lit ? finding.hops.map((h) => h.id) : null;
  const cutEdge = finding && cut ? cutOf(finding)?.edge ?? null : null;
  return (
    <div className={cn("surface h-full min-h-0 overflow-hidden rounded-lg p-2 transition-opacity duration-700", t > 0.04 ? "opacity-100" : "opacity-0")}>
      <FlatView
        graph={data.graph} findings={data.findings} layout={null}
        route={route} routeEdges={edges} chalk={null} chalkRoute={false}
        pitch={-1} cutEdge={cutEdge} onSelectNode={() => {}}
        label="The example company's graph: identities on the left, data on the right"
      />
    </div>
  );
}

function Problem({ finding, t }: { finding: Finding; t: number }) {
  const n = revealed(t, finding.hops.length, 0.05, 0.55);
  const joined = t >= 0.68;
  return (
    <div className="flex h-full flex-col justify-center gap-6">
      <Title kicker="Before you merge">Can this change let someone reach production data?</Title>
      <ol className="grid grid-cols-4 gap-3">
        {finding.hops.map((h, i) => (
          <In key={h.id} on={i < n} as="li">
            <div className={cn("surface relative h-full space-y-2 rounded-lg p-3 transition-colors duration-500", joined && "border-rope/60 bg-rope-tint/40")}>
              <p className="text-[14px] font-medium text-ink-3">{OWNER[`${h.src.layer}>${h.dst.layer}`] ?? "Configuration"}</p>
              <p className="text-[16px] leading-snug text-snow">{h.src.name} <span className="text-ink-3">{h.verb}</span> {h.dst.name}</p>
              <p className={cn("flex items-center gap-1 text-[16px] leading-snug", joined ? "text-rope" : "text-ink-2")}>
                {joined ? <ArrowRightIcon className="size-3.5" aria-hidden /> : <CheckIcon className="size-3.5" aria-hidden />}
                {joined ? `Hop ${i + 1} of a route` : "Looks fine on its own"}
              </p>
            </div>
          </In>
        ))}
      </ol>
      <In on={joined}>
        <p className="rounded-lg border border-rope/40 bg-rope-tint/60 px-4 py-3 text-body-m text-snow">
          Joined: <span className="text-rope">{finding.foothold.name}</span> reaches <span className="text-rope">{finding.jewel.name}</span> in {finding.hops.length} hops.
          No single review can see it.
        </p>
      </In>
    </div>
  );
}

function Read({ data, t }: { data: SiteData; t: number }) {
  const groups = inputGroups(data);
  const n = revealed(t, groups.length, 0.05, 0.6);
  return (
    <div className="flex h-full flex-col justify-center gap-5">
      <Title kicker="Step 1">Read the files you already have</Title>
      <ul className="grid grid-cols-3 gap-3">
        {groups.map((g, i) => (
          <In key={g.kind} on={i < n} as="li">
            <div className="surface h-full space-y-1.5 rounded-lg p-3">
              <p className="flex items-center gap-2 text-heading-s text-snow"><FileCode2Icon className="size-4 text-rope" aria-hidden />{g.title}</p>
              <p className="font-mono text-[13px] leading-snug text-ink-3">
                {g.files.slice(0, 2).map((f) => f.file.replace(/^repos\//, "")).join(" · ")}{g.files.length > 2 ? ` +${g.files.length - 2}` : ""}
              </p>
            </div>
          </In>
        ))}
      </ul>
      <In on={t > 0.7}>
        <p className="flex flex-wrap gap-2">
          {["No AWS account", "No GitHub token", "No API key", "Nothing read from a laptop"].map((x) => (
            <span key={x} className="rounded-full border border-line-strong px-3 py-1 text-[16px] leading-snug text-ink-2">{x}</span>
          ))}
        </p>
      </In>
    </div>
  );
}

function GraphScene({ data, t }: { data: SiteData; t: number }) {
  const on = t > 0.12;
  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)] gap-5">
      <div className="flex flex-col justify-center gap-5">
        <Title kicker="Step 2">Join them into one Relate graph</Title>
        <div className="grid grid-cols-2 gap-4">
          <div><p className="font-display text-stat text-snow"><NumberFlow value={on ? data.stats.nodes : 0} /></p><p className="text-[16px] leading-snug text-ink-3">nodes</p></div>
          <div><p className="font-display text-stat text-snow"><NumberFlow value={on ? data.stats.edges : 0} /></p><p className="text-[16px] leading-snug text-ink-3">edges</p></div>
        </div>
        <ul className="space-y-1.5">
          {layerCounts(data).map((l, i) => (
            <In key={l.layer} on={t > 0.25 + i * 0.08} as="li">
              <span className="flex items-center justify-between gap-3 border-t border-line pt-1 text-[16px] leading-snug text-ink-2"><span>{layerName(l.layer)}</span><span className="text-ink-3">{l.count} {plural(l.count, "node")}</span></span>
            </In>
          ))}
        </ul>
      </div>
      <Graph data={data} finding={null} lit={false} cut={false} t={t} />
    </div>
  );
}

function Routes({ data, finding, t }: { data: SiteData; finding: Finding; t: number }) {
  const { stats } = data;
  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)] gap-5">
      <div className="flex min-w-0 flex-col justify-center gap-4">
        <Title kicker="Step 3">One query finds every route</Title>
        <pre className="surface overflow-hidden rounded-lg p-3 font-mono text-[13px] leading-relaxed text-ink-2">{ROUTE_CYPHER}</pre>
        <In on={t > 0.35}>
          <p className="font-display text-stat text-rope">{stats.routes}<span className="ml-3 font-sans text-[22px] font-normal text-ink-2">attack paths{stats.all_routes ? `, ${stats.all_routes} routes` : ""}</span></p>
          <p className="text-[16px] leading-snug text-ink-3">{stats.reachable} reachable, {stats.unknown} unknown (not guessed)</p>
        </In>
      </div>
      <Graph data={data} finding={finding} lit={t > 0.3} cut={false} t={1} />
    </div>
  );
}

function Evidence({ data, finding, t }: { data: SiteData; finding: Finding; t: number }) {
  const n = revealed(t, finding.hops.length, 0.06, 0.7);
  return (
    <div className="flex h-full flex-col justify-center gap-4">
      <Title kicker="Step 3, in detail">Every hop cites a file and a line</Title>
      <ol className="space-y-2">
        {finding.hops.map((h, i) => {
          const e = h.evidence.map((k) => data.evidence[k]).find(Boolean);
          return (
            <In key={h.id} on={i < n} as="li">
              <div className="surface grid grid-cols-[2rem_minmax(0,1fr)_minmax(0,1.2fr)] items-start gap-3 rounded-lg px-3 py-2">
                <span className="grid size-7 place-items-center rounded-full bg-rope-tint font-display text-rope">{i + 1}</span>
                <p className="text-[16px] leading-snug text-snow">{h.src.name} <span className="text-ink-3">{h.verb}</span> {h.dst.name}</p>
                {e ? (
                  <p className="min-w-0 font-mono text-[0.7rem] leading-snug text-ink-2">
                    <span className="text-rope">{e.file.replace(/^repos\//, "")}:{e.line}</span><br />
                    <span className="block truncate text-ink-3">{e.excerpt}</span>
                  </p>
                ) : <p className="text-[16px] leading-snug text-ink-3">no file cited</p>}
              </div>
            </In>
          );
        })}
      </ol>
    </div>
  );
}

function Fixes({ data, finding, t }: { data: SiteData; finding: Finding; t: number }) {
  const out = fixOutcomes(finding);
  const best = bestFix(finding);
  const rejected = out.breaks.slice(0, 3);
  const rows = [...rejected.map((f) => ({ f, ok: false })), ...(best ? [{ f: best, ok: true }] : [])];
  const n = revealed(t, rows.length, 0.1, 0.75);
  return (
    <div className="grid h-full grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] gap-5">
      <div className="flex min-w-0 flex-col justify-center gap-4">
        <Title kicker="Step 4">Test each fix on a copy, then scan again</Title>
        <p className="text-[16px] leading-snug text-ink-3">
          {finding.fixes.length} candidates for this route: {out.accepted.length} accepted, {out.breaks.length} break an intended flow, {out["no-effect"].length} leave it open.
        </p>
        <ul className="space-y-2">
          {rows.map(({ f, ok }, i) => (
            <In key={f.candidate} on={i < n} as="li">
              <div className={cn("flex items-start gap-3 rounded-lg border px-3 py-2", ok ? "border-rope/50 bg-rope-tint/50" : "border-line bg-raised")}>
                {ok ? <CheckIcon className="mt-0.5 size-4 shrink-0 text-rope" aria-label="accepted" /> : <XIcon className="mt-0.5 size-4 shrink-0 text-ink-3" aria-label="rejected" />}
                <div className="min-w-0">
                  <p className={cn("text-[16px] leading-snug", ok ? "text-snow" : "text-ink-2 line-through decoration-ink-4")}>{f.title}</p>
                  <p className="text-[13px] text-ink-3">
                    {ok
                      ? `Accepted: closes ${closesCount(f)} ${plural(closesCount(f), "path")}, breaks no intended flow`
                      : `Rejected: breaks ${f.broken_flows?.join(", ") ?? "an intended flow"}`}
                  </p>
                </div>
              </div>
            </In>
          ))}
        </ul>
      </div>
      <Graph data={data} finding={finding} lit cut={t > 0.75} t={1} />
    </div>
  );
}

function Plan({ data, t }: { data: SiteData; t: number }) {
  const plan = data.plan;
  const steps = plan?.steps ?? [];
  const n = revealed(t, steps.length, 0.06, 0.6);
  const { stats } = data;
  return (
    <div className="grid h-full grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-6">
      <div className="flex min-w-0 flex-col justify-center gap-4">
        <Title kicker="Step 5">One plan, verified as one change</Title>
        <ol className="space-y-1.5">
          {steps.map((s, i) => (
            <In key={s.candidate} on={i < n} as="li">
              <p className="flex items-baseline gap-3 border-t border-line pt-1.5 text-[16px] leading-snug text-snow">
                <span className="font-display text-rope">{s.order}</span>
                <span className="min-w-0 truncate">{s.title}</span>
                {s.needs?.length ? <span className="shrink-0 rounded-full border border-chalk/50 px-2 text-[0.7rem] text-chalk">needs a commit SHA</span> : null}
              </p>
            </In>
          ))}
        </ol>
      </div>
      <div className="flex flex-col justify-center gap-5">
        <In on={t > 0.62}>
          <p className="font-display text-stat text-rope">{stats.closed_by_plan} of {stats.routes}</p>
          <p className="text-[16px] leading-snug text-ink-3">paths closed by {steps.length} tested {plural(steps.length, "patch", "patches")}, {stats.lines_changed} lines</p>
        </In>
        <In on={t > 0.72}>
          <p className="font-display text-stat text-snow">{stats.flows_broken} of {stats.flows}</p>
          <p className="text-[16px] leading-snug text-ink-3">intended flows broken</p>
        </In>
        <In on={t > 0.82}>
          <p className="text-[16px] leading-snug text-ink-2">The last path is a person's own access to data their job needs. Every fix breaks that flow, so it is reported as accepted risk, not patched.</p>
        </In>
      </div>
    </div>
  );
}

function PullRequest({ data, t }: { data: SiteData; t: number }) {
  const pr = data.pr_example;
  const rows = (pr?.rows ?? []).filter((r) => r.kind === "opened").slice(0, 4);
  const n = revealed(t, rows.length, 0.35, 0.8);
  const ex = example(data);
  const best = ex?.best;
  return (
    <div className="flex h-full flex-col justify-center gap-4">
      <Title kicker="Every pull request">The check fails before the route is merged</Title>
      <div className="surface overflow-hidden rounded-lg">
        <div className="flex items-center gap-3 border-b border-line px-4 py-2.5">
          <GitPullRequestArrowIcon className="size-4 text-ink-2" aria-hidden />
          <p className="text-[16px] leading-snug text-snow">Widen iam:PassRole on the preview role</p>
          <span className="ml-auto text-[13px] text-ink-3">acme/infra · #482</span>
        </div>
        <In on={t > 0.15}>
          <div className="flex items-center gap-3 border-b border-line bg-rope-tint/40 px-4 py-2">
            <XIcon className="size-4 text-rope" aria-hidden />
            <p className="text-[16px] leading-snug text-snow">Foothold: <span className="text-rope">{pr?.opened ?? 0} {plural(pr?.opened ?? 0, "path")} opened</span>, {pr?.changed ?? 0} changed, {pr?.closed ?? 0} closed</p>
            <span className="ml-auto text-[13px] text-rope">Failing</span>
          </div>
        </In>
        <ul className="divide-y divide-line">
          {rows.map((r, i) => (
            <In key={r.id} on={i < n} as="li">
              <p className="truncate px-4 py-1.5 font-mono text-[0.7rem] text-ink-2"><span className="text-rope">opened {r.id}</span> {r.route.join(" → ")}</p>
            </In>
          ))}
        </ul>
        {best && (
          <In on={t > 0.85}>
            <p className="border-t border-line px-4 py-2 text-[16px] leading-snug text-ink-2">Tested fix: <span className="text-snow">{best.title}</span></p>
          </In>
        )}
      </div>
    </div>
  );
}

function Agent({ scenario, t }: { scenario: Scenario | null; t: number }) {
  const opened = scenario?.result.opened[0];
  const added = (scenario?.patch ?? "").split("\n").filter((l) => l.startsWith("+") && !l.startsWith("+++")).slice(0, 8);
  const n = revealed(t, added.length, 0.12, 0.45);
  return (
    <div className="grid h-full grid-cols-2 gap-5">
      <div className="flex min-w-0 flex-col justify-center gap-4">
        <Title kicker="Every coding agent">Stopped before the edit lands</Title>
        <p className="text-[16px] leading-snug text-ink-2">{scenario?.story ?? "An agent adds an MCP server that holds a production AWS profile."}</p>
        <p className="text-[16px] leading-snug text-ink-3">The same check runs as a pre-edit hook in Claude Code, Codex and Gemini CLI.</p>
      </div>
      <div className="flex min-w-0 flex-col justify-center gap-3">
        <div className="overflow-hidden rounded-lg border border-line-strong bg-[#15120f] text-[#f1ece4]">
          <p className="flex items-center gap-2 border-b border-white/10 px-3 py-1.5 text-[13px] text-white/60"><BotIcon className="size-3.5" aria-hidden />Edit {scenario?.file.replace(/^repos\//, "") ?? "acme-api/.mcp.json"}</p>
          <pre className="px-3 py-2 font-mono text-[13px] leading-relaxed">
            {added.slice(0, n).map((l, i) => <span key={i} className="block text-[#f6a184]">{l}</span>)}
          </pre>
        </div>
        <In on={t > 0.55}>
          <div className="rounded-lg border border-rope/60 bg-rope-tint/60 p-3">
            <p className="flex items-center gap-2 text-[16px] leading-snug text-snow"><ShieldAlertIcon className="size-4 text-rope" aria-hidden />foothold gate: <span className="text-rope">deny</span></p>
            {opened && <p className="mt-1 font-mono text-[13px] leading-snug text-ink-2">opens {opened.id}: {opened.route.join(" → ")}</p>}
          </div>
        </In>
      </div>
    </div>
  );
}

const STAGES = [
  { icon: BotIcon, where: "Agent edits a file", what: "Pre-edit hook", cmd: "foothold gate" },
  { icon: GitPullRequestArrowIcon, where: "Pull request", what: "GitHub Action, comment, SARIF", cmd: "foothold diff" },
  { icon: GitMergeIcon, where: "Merge to main", what: "Scan into a Relate store", cmd: "foothold scan" },
  { icon: TerminalIcon, where: "Any time", what: "Explain, fix, query, MCP", cmd: "foothold why · fix · mcp" },
];

function Workflow({ t }: { t: number }) {
  const n = revealed(t, STAGES.length, 0.08, 0.6);
  return (
    <div className="flex h-full flex-col justify-center gap-6">
      <Title kicker="Where it runs">Wherever a change to access happens</Title>
      <ol className="grid grid-cols-4 gap-3">
        {STAGES.map((s, i) => (
          <In key={s.where} on={i < n} as="li">
            <div className={cn("surface relative h-full space-y-2 rounded-lg p-3", i === n - 1 && t < 0.9 && "border-rope/60")}>
              <s.icon className="size-5 text-rope" aria-hidden />
              <p className="text-heading-s text-snow">{s.where}</p>
              <p className="text-[16px] leading-snug text-ink-3">{s.what}</p>
              <p className="font-mono text-[0.7rem] text-rope">{s.cmd}</p>
              {i < STAGES.length - 1 && <ArrowRightIcon aria-hidden className="absolute top-1/2 -right-3 z-10 size-4 -translate-y-1/2 text-rope" />}
            </div>
          </In>
        ))}
      </ol>
      <In on={t > 0.7}>
        <p className="text-[16px] leading-snug text-ink-2">Same scanner, same graph, same verdicts at every stage. Everything runs on files: no cloud credentials in the pipeline.</p>
      </In>
    </div>
  );
}

function Try() {
  const links: [string, string][] = [
    ["/tour", "Take the 3-minute tour"], ["/dashboard", "Open the live dashboard"], ["/try", "Try a pull request"], ["/repos", "Scan a real repository"],
  ];
  return (
    <div className="flex h-full flex-col items-start justify-center gap-6">
      <Title kicker="Foothold">Every breach starts with a foothold. Close it before merge.</Title>
      <div className="flex flex-wrap gap-2">
        {links.map(([href, label], i) => (
          <Link key={href} href={href} className={buttonVariants({ variant: i === 0 ? "default" : "outline" })}>{label}</Link>
        ))}
      </div>
      <p className="text-[16px] leading-snug text-ink-3">foothold.pallabdas.me · github.com/PDGamerSG/foothold · built on Relate</p>
    </div>
  );
}

/** The stage's content for one scene at time t. */
export function SceneView({ id, data, scenario, t }: { id: SceneId; data: SiteData; scenario: Scenario | null; t: number }) {
  const f = example(data)?.finding ?? null;
  if (!f && ["problem", "routes", "evidence", "fixes"].includes(id)) {
    return <p className="text-body-m text-ink-3">This scan has no reachable route to show.</p>;
  }
  switch (id) {
    case "problem": return <Problem finding={f!} t={t} />;
    case "read": return <Read data={data} t={t} />;
    case "graph": return <GraphScene data={data} t={t} />;
    case "routes": return <Routes data={data} finding={f!} t={t} />;
    case "evidence": return <Evidence data={data} finding={f!} t={t} />;
    case "fixes": return <Fixes data={data} finding={f!} t={t} />;
    case "plan": return <Plan data={data} t={t} />;
    case "pull-request": return <PullRequest data={data} t={t} />;
    case "agent": return <Agent scenario={scenario} t={t} />;
    case "workflow": return <Workflow t={t} />;
    case "try": return <Try />;
  }
}

