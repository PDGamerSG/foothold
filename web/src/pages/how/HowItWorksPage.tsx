import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react";
import { useCallback, useMemo } from "react";
import { Link, useSearch, useLocation } from "wouter";
import { Kicker } from "@/components/Kicker";
import { AppShell } from "@/components/AppShell";
import { Stat } from "@/components/Stat";
import { Button, buttonVariants } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useSite } from "@/lib/DataProvider";
import { cutOf, routeKeys } from "@/lib/data";
import type { Finding, SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { FlatView } from "@/pages/explore/FlatView";
import { Footer } from "@/pages/landing/sections/Footer";
import { example, STEPS, type StepId } from "./explain";
import { leadOf, StepPanel } from "./StepPanels";

const OWNER: Record<string, string> = {
  "identity>identity": "Identity list",
  "identity>ci": "GitHub settings",
  "identity>agent": "AI agent setup",
  "agent>ci": "AI agent setup",
  "ci>cloud": "OIDC trust policy",
  "cloud>cloud": "IAM policy",
  "cloud>data": "Data access",
  "identity>cloud": "IAM users",
};

/** The problem in one picture: each hop of the example route is a setting someone reviewed and accepted alone. */
function Problem({ finding }: { finding: Finding }) {
  return (
    <section aria-labelledby="problem" className="space-y-6">
      <div className="space-y-2">
        <h2 id="problem" className="text-heading-m text-snow">The problem</h2>
        <p className="max-w-3xl text-body-m text-ink-2">
          Every setting below was reviewed by a different person, in a different tool, and each one is fine on its own.
          Put together, they let <span className="text-snow">{finding.foothold.name}</span> read <span className="text-snow">{finding.jewel.name}</span>.
        </p>
      </div>
      <ol className="grid gap-3 md:grid-cols-4">
        {finding.hops.map((h, i) => (
          <li key={h.id} className="surface relative space-y-2 rounded-lg p-4">
            <p className="label text-ink-3">{OWNER[`${h.src.layer}>${h.dst.layer}`] ?? "Configuration"}</p>
            <p className="text-body-m text-snow">{h.src.name} <span className="text-ink-3">{h.verb}</span> {h.dst.name}</p>
            <p className="text-body-s text-lichen">Looks fine on its own</p>
            {i < finding.hops.length - 1 && (
              <ArrowRightIcon aria-hidden className="absolute top-1/2 -right-3 z-10 hidden size-4 -translate-y-1/2 text-rope md:block" />
            )}
          </li>
        ))}
      </ol>
      <div className="rounded-lg border border-rope/30 bg-rope-tint/60 p-4">
        <p className="text-body-m text-snow">
          Joined: {routeKeys(finding).length - 1} hops from <span className="text-rope">{finding.foothold.name}</span> to <span className="text-rope">{finding.jewel.name}</span>.
        </p>
        <p className="mt-1 text-body-s text-ink-2">
          No single review can see this chain. Foothold puts all the settings in one graph, so the chain is one query away, and it is
          caught in the pull request that creates it.
        </p>
      </div>
    </section>
  );
}

/** What the graph picture shows at each step: nothing lit, the whole graph, the route, then the cut. */
function graphState(step: StepId, finding: Finding) {
  const route = routeKeys(finding);
  const edges = finding.hops.map((h) => h.id);
  const cut = cutOf(finding)?.edge ?? null;
  switch (step) {
    case "read": return { route: [] as string[], routeEdges: [] as string[], cut: null, caption: "Not built yet: the files are still separate." };
    case "graph": return { route: null, routeEdges: null, cut: null, caption: "The whole graph. Each dot is a node, each line an edge." };
    case "routes": return { route, routeEdges: edges, cut: null, caption: `One route in red: ${finding.foothold.name} to ${finding.jewel.name}.` };
    case "fixes": return { route, routeEdges: edges, cut, caption: "The best fix cuts the edge marked X. The rest of the route goes grey." };
    case "gate": return { route, routeEdges: edges, cut: null, caption: "A pull request that brings this route back fails the check." };
  }
}

function Dashboard({ data, finding }: { data: SiteData; finding: Finding }) {
  const search = useSearch();
  const [, navigate] = useLocation();
  const step: StepId = useMemo(() => {
    const s = new URLSearchParams(search).get("step");
    return STEPS.some((x) => x.id === s) ? (s as StepId) : "read";
  }, [search]);
  const index = STEPS.findIndex((s) => s.id === step);
  const go = useCallback((id: StepId) => navigate(`/how-it-works?step=${id}`, { replace: true }), [navigate]);
  const g = graphState(step, finding);
  const lead = leadOf(step, data, finding);

  return (
    <section aria-labelledby="steps" className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <h2 id="steps" className="text-heading-m text-snow">How Foothold works, in five steps</h2>
          <p className="text-body-m text-ink-3">Every figure comes from the real scan of Acme, a fictional company.</p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" disabled={index === 0} onClick={() => go(STEPS[index - 1].id)}>
            <ArrowLeftIcon data-icon="inline-start" />Back
          </Button>
          <Button size="sm" disabled={index === STEPS.length - 1} onClick={() => go(STEPS[index + 1].id)}>
            Next step<ArrowRightIcon data-icon="inline-end" />
          </Button>
        </div>
      </div>

      <Tabs value={step} onValueChange={(v) => go(v as StepId)} className="gap-6">
        <TabsList variant="line" className="h-auto! w-full justify-start gap-2 overflow-x-auto p-0">
          {STEPS.map((s, i) => (
            <TabsTrigger
              key={s.id} value={s.id}
              className={cn(
                "h-auto! min-w-44 flex-1 flex-col items-start gap-1 rounded-lg border-line! bg-raised! px-3 py-2.5 text-left whitespace-normal after:hidden",
                "data-active:border-rope/50! data-active:bg-rope-tint/50!",
              )}
            >
              <span className="flex items-center gap-2">
                <span className={cn("grid size-5 place-items-center rounded-full font-display text-[0.8rem] ring-1 ring-inset", i <= index ? "bg-rope-tint text-rope ring-rope/40" : "text-ink-3 ring-line-strong")}>{i + 1}</span>
                <span className="text-heading-s text-snow">{s.title}</span>
              </span>
              <span className="text-body-s font-normal text-ink-3">{s.short}</span>
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="space-y-6">
        <div key={step} className="max-w-4xl animate-in space-y-2 fade-in duration-200 motion-reduce:animate-none">
          <p className="text-body-l text-snow">{lead.what}</p>
          <p className="text-body-m text-ink-3">{lead.why}</p>
        </div>
        <figure className="surface flex flex-col rounded-lg p-3">
          {/* Under 704 px the drawing keeps its width and scrolls sideways, so names stay readable. */}
          <div className="overflow-x-auto">
          <div className={cn("aspect-[15/8] max-h-[30rem] w-full min-w-[44rem] transition-opacity duration-300", step === "read" && "opacity-40")}>
            <FlatView
              graph={data.graph} findings={data.findings} layout={null}
              route={g.route} routeEdges={g.routeEdges} chalk={null} chalkRoute={false}
              pitch={-1} cutEdge={g.cut} onSelectNode={(key) => navigate(`/explore?node=${encodeURIComponent(key)}&view=flat`)}
              label="The Acme graph: identities on the left, data on the right"
            />
          </div>
          </div>
          <figcaption className="border-t border-line px-1 pt-3 text-body-s text-ink-3">{g.caption}</figcaption>
        </figure>
        <StepPanel step={step} data={data} finding={finding} className="max-w-4xl" />
      </div>
    </section>
  );
}

const WORDS: [string, string][] = [
  ["Foothold", "Where an attacker could start: an outside contributor, a laptop, the maintainer of a third-party action or MCP package."],
  ["Crown jewel", "The production data you protect, such as the customer-data bucket or the database password."],
  ["Route", "A chain of edges from a foothold to a crown jewel. The 3D explorer draws it as a climbing route."],
  ["Hop", "One edge on a route, with the file and line it comes from."],
  ["Intended flow", "Access the company needs, written in foothold.yml. A fix that breaks one is rejected."],
  ["Unknown", "A hop the scan cannot decide. Foothold says so instead of guessing."],
];

export default function HowItWorksPage() {
  const { data } = useSite();
  const ex = example(data);
  const { stats } = data;
  return (
    <AppShell title="How it works">
      <div className="mx-auto max-w-6xl space-y-16 px-6 py-14 md:px-10">
        <header className="space-y-8">
          <div className="space-y-4">
            <Kicker label="How it works" />
            <h1 className="max-w-4xl font-display text-display-m text-snow md:text-display-l">Before you merge: can this change let someone reach production data?</h1>
            <p className="max-w-3xl text-body-l text-ink-2">
              Foothold answers that for every pull request. It reads your GitHub Actions, AWS IAM, developer identities and AI agent
              settings, joins them into one graph, finds every route to your production data, and tests which fix closes each route
              without breaking the deploy.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-6 border-t border-line pt-6 md:grid-cols-4">
            <Stat value={stats.nodes + stats.edges} label={`Graph facts: ${stats.nodes} nodes, ${stats.edges} edges`} />
            <Stat value={stats.routes} label={`Attack paths to production data${stats.all_routes ? ` (${stats.all_routes} routes in all)` : ""}`} />
            <Stat value={stats.closed_by_plan} suffix={` of ${stats.routes}`} label={`Closed by ${stats.plan_patches} tested patches`} />
            <Stat value={stats.flows_broken} label={`Intended flows broken, of ${stats.flows}`} />
          </div>
        </header>

        {ex && <Problem finding={ex.finding} />}
        {ex && <Dashboard data={data} finding={ex.finding} />}

        <section aria-labelledby="words" className="space-y-4">
          <h2 id="words" className="text-heading-m text-snow">Words used on this site</h2>
          <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">
            {WORDS.map(([term, meaning]) => (
              <div key={term} className="border-t border-line pt-3">
                <dt className="text-heading-s text-snow">{term}</dt>
                <dd className="mt-1 text-body-s text-ink-3">{meaning}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="next" className="surface flex flex-col gap-4 rounded-lg p-6 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <h2 id="next" className="text-heading-m text-snow">See it on the whole scan</h2>
            <p className="text-body-s text-ink-3">Walk every route in 3D, open the fix plan, or run the graph queries yourself.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href={ex ? `/explore?route=${ex.finding.id}` : "/explore"} className={buttonVariants()}>Explore the routes</Link>
            <Link href="/plan" className={buttonVariants({ variant: "outline" })}>Fix plan</Link>
            <Link href="/queries" className={buttonVariants({ variant: "outline" })}>Graph queries</Link>
          </div>
        </section>
      </div>
      <Footer />
    </AppShell>
  );
}
