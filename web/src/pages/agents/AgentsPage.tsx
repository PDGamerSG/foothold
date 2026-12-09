import { useState } from "react";
import { Link } from "wouter";
import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";
import { Kicker } from "@/components/Kicker";
import { buttonVariants } from "@/components/ui/button";
import type { AgentId } from "@/lib/agents";
import { Footer } from "@/pages/landing/sections/Footer";
import { AgentGraph } from "./AgentGraph";
import { GateDemo, GateExplainer, GateSetup } from "./GateDemo";
import { McpSection } from "./McpSection";

const WORDS: [string, string][] = [
  ["Foothold", "A place an attacker can start from: a developer's laptop, any GitHub user who opens an issue, the maintainer of a package your tools download."],
  ["Crown jewel", "Production data you must protect, such as the customer data bucket or the database password."],
  ["Route", "A chain of steps (hops) from a foothold to a crown jewel, each backed by a file and line. Reachable means every hop is certain; unknown means one hop depends on something files cannot show."],
  ["Intended flow", "Access the business needs, such as the deploy job updating the API. A change that breaks one is refused, even if it closes routes."],
  ["MCP", "Model Context Protocol: how a coding agent calls tools on a server. An MCP server can hold credentials, which makes it part of a route."],
];

function SectionHead({ id, n, title, children }: { id: string; n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="max-w-3xl space-y-2">
      <p className="label text-ink-3">Part {n} of 3</p>
      <h2 id={id} className="flex items-center gap-2 text-heading-m text-snow"><span aria-hidden className="h-4 w-1 rounded-full bg-rope" />{title}</h2>
      <div className="space-y-2 text-body-m text-ink-2">{children}</div>
    </div>
  );
}

export default function AgentsPage() {
  const [agent, setAgent] = useState<AgentId>("claude");
  return (
    <AppShell title="Connect an agent">
      <div className="mx-auto max-w-6xl space-y-14 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Connect an agent" />
          <h1 className="font-display text-display-m text-snow">Let a coding agent check its own edits.</h1>
          <p className="text-body-l text-ink-2">
            Coding agents such as Claude Code, Codex and Gemini CLI now change workflows, cloud permissions and their own tool lists.
            Foothold plugs into them in two ways: a check that runs before every edit and refuses one that would let an outsider reach
            production data, and the graph itself over MCP, so the agent can ask who reaches what before it changes anything.
          </p>
          <DataNote what="How a coding agent uses Foothold. The live check and the agent graph run on the Acme example; the repositories graph is also offered over MCP." />
        </header>

        <section aria-labelledby="words" className="space-y-3">
          <h2 id="words" className="text-heading-s text-snow">Words on this page</h2>
          <dl className="grid gap-x-8 gap-y-3 md:grid-cols-2 lg:grid-cols-3">
            {WORDS.map(([term, meaning]) => (
              <div key={term} className="border-t border-line pt-2">
                <dt className="text-heading-s text-snow">{term}</dt>
                <dd className="mt-0.5 text-body-s text-ink-3">{meaning}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="gate" className="space-y-6">
          <SectionHead id="gate" n={1} title="Stop a risky edit before it happens">
            <p>The agent asks Foothold before it saves a file. A change that opens a route is refused, and the agent is told why.</p>
          </SectionHead>
          <GateExplainer />
          <GateDemo agent={agent} setAgent={setAgent} />
          <GateSetup agent={agent} setAgent={setAgent} />
        </section>

        <section aria-labelledby="mcp" className="space-y-6">
          <SectionHead id="mcp" n={2} title="Give the agent the graph">
            <p>
              The same graph the dashboard reads is served over MCP, read-only. Add it to an agent and it can answer security
              questions itself: which routes reach a crown jewel, what one leaked token reaches, whether a change is safe.
            </p>
          </SectionHead>
          <McpSection agent={agent} />
        </section>

        <section aria-labelledby="agents-graph" className="space-y-6">
          <SectionHead id="agents-graph" n={3} title="Agents are part of the graph too">
            <p>
              Foothold reads each agent's MCP configuration and its CI workflow, and joins them to the people, jobs and cloud roles
              around it. So an agent is a hop like any other: whoever can instruct it, or change the code of a server it starts,
              gets what that agent can touch.
            </p>
          </SectionHead>
          <AgentGraph />
        </section>

        <section aria-labelledby="next" className="surface flex flex-col gap-4 rounded-lg p-6 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <h2 id="next" className="text-heading-m text-snow">The same check, on a pull request</h2>
            <p className="text-body-s text-ink-3">The hook checks one edit as the agent makes it. The pull request page runs the same comparison on a whole change.</p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Link href="/try" className={buttonVariants()}>Try a pull request</Link>
            <Link href="/console" className={buttonVariants({ variant: "outline" })}>Cypher console</Link>
          </div>
        </section>
      </div>
      <Footer />
    </AppShell>
  );
}
