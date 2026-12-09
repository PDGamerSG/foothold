import { useState } from "react";
import { Link } from "wouter";
import { Button } from "@/components/ui/button";
import { factTotal, percent, relWords, repoComparison, routeFacts, shortRepo, type EvaluationData } from "@/lib/evaluation";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { BarList } from "@/pages/dashboard/marks";
import { CompareBars, LiveFrame, Section, SourceLink, Table, td, tdNum } from "./parts";

const CHECK_WORDS: Record<string, string> = {
  "unpinned-action": "third-party actions used by tag instead of a fixed commit",
  "no-permissions": "workflows with no permissions block",
  "outsider-runs-code": "jobs an outsider can run code in",
  "outsider-reaches": "outsider routes to a secret or token",
  "known-compromised-action": "actions with a known compromise",
  "outsider-maybe-runs-code": "jobs an outsider may run code in",
};

function AcmePanel({ ev }: { ev: EvaluationData }) {
  const f = ev.flat.acme.facts, r = ev.flat.acme.routes;
  const facts = useLiveQuery(f.cypher, {}, f, "acme");
  const routes = useLiveQuery(r.cypher, {}, r, "acme");
  const total = facts.result ? factTotal(facts.result) : 0;
  const rf = routes.result ? routeFacts(routes.result) : null;
  return (
    <LiveFrame
      title="Acme example" question="Risky facts one at a time, against the routes that join them."
      states={[facts, routes]} rerun={() => { facts.rerun(); routes.rerun(); }}
      cyphers={[{ label: "Every risky fact, by kind", cypher: f.cypher }, { label: "Every route, with the facts it uses", cypher: r.cypher }]}
    >
      {rf && (
        <>
          <CompareBars
            bars={[
              { label: "Flat list", sub: "risky facts, each flagged on its own", value: total, tone: "flat" },
              { label: "Graph", sub: "routes that join them to a crown jewel", value: rf.routes, tone: "graph" },
              { label: "Choke facts", sub: "facts that between them sit on every route", value: rf.cover.length, tone: "graph" },
            ]}
          />
          <p className="text-body-m text-ink-2">
            A flat list hands a reviewer {total} items of equal weight. The graph shows that {total - rf.factsOnRoutes} of them are on
            no route to a crown jewel, joins the other {rf.factsOnRoutes} into {rf.routes} routes, and finds {rf.cover.length} facts that
            between them sit on every route: the place to start.
          </p>
          <div className="space-y-2">
            <h4 className="text-heading-s text-snow">The facts that carry the most routes</h4>
            <BarList
              unit={`of ${rf.routes} routes`} max={rf.routes}
              bars={rf.edges.slice(0, 4).map((e) => ({
                label: `${e.src} → ${e.dst}`, sub: relWords(e.type), value: e.routes,
                title: `${e.src} ${relWords(e.type)} ${e.dst}: on ${e.routes} of ${rf.routes} routes (${percent(e.routes, rf.routes)}%)`,
              }))}
            />
            <p className="text-body-s text-ink-3">
              The top one is on {percent(rf.edges[0]?.routes ?? 0, rf.routes)}% of all routes. Whether a real edit removes it is a
              separate question: see part 3. Every route is drawn in the <Link href="/explore" className="text-snow underline underline-offset-4">explorer</Link>.
            </p>
          </div>
        </>
      )}
    </LiveFrame>
  );
}

function ReposPanel({ ev }: { ev: EvaluationData }) {
  const repos = ev.flat.repos;
  const live = useLiveQuery(repos.routes.cypher, {}, repos.routes, "repos");
  const [all, setAll] = useState(false);
  const c = live.result ? repoComparison(repos.per_repo, live.result) : null;
  const checks = Object.entries(repos.by_check).sort((a, b) => b[1] - a[1]);
  const loudest = c?.rows[0];
  const shown = c ? (all ? c.rows : c.rows.slice(0, 6)) : [];
  return (
    <LiveFrame
      title="Your repositories" question={`${repos.repositories} public repositories of one account, joined in one graph.`}
      states={[live]} rerun={live.rerun}
      cyphers={[{ label: "Routes per repository, and how many any GitHub user can start", cypher: repos.routes.cypher }]}
    >
      {c && (
        <>
          <CompareBars
            bars={[
              { label: "Per-line checks", sub: `warnings in ${c.reposWithWarnings} of ${repos.repositories} repositories`, value: c.warnings, tone: "flat" },
              { label: "Graph", sub: `routes to a secret, token, cloud role or runner, in ${c.reposWithRoutes} repositories`, value: c.routes, tone: "graph" },
              { label: "From any GitHub user", sub: `routes an outsider can start, in ${c.reposFromAnyone} repositories`, value: c.fromAnyone, tone: "graph" },
            ]}
          />
          <p className="text-body-m text-ink-2">
            Most warnings are {checks.slice(0, 2).map(([id, n]) => `${CHECK_WORDS[id] ?? id} (${n})`).join(" and ")}: worth
            fixing, but no warning says what an attacker gets. The graph does, and it puts the {c.fromAnyone} routes that any GitHub
            user can start at the top.
            {loudest && (
              <>
                {" "}The repository with the most warnings, {shortRepo(loudest.repo)} ({loudest.warnings}),{" "}
                {loudest.fromAnyone ? `has ${loudest.fromAnyone} of them.` : "has none of them."}
              </>
            )}
          </p>
          <div className="space-y-2">
            <h4 className="text-heading-s text-snow">Per repository</h4>
            <Table head={["Repository", "Warnings", "Routes", "From any GitHub user"]} minWidth={420} caption="Warnings and routes per repository">
              {shown.map((r) => (
                <tr key={r.repo} className="border-b border-line/60 last:border-0">
                  <td className={`${td} wrap-anywhere`}>
                    <Link href={`/repos/${encodeURIComponent(shortRepo(r.repo))}`} className="text-ink-2 hover:text-snow">{shortRepo(r.repo)}</Link>
                  </td>
                  <td className={tdNum}>{r.warnings}</td>
                  <td className={tdNum}>{r.routes}</td>
                  <td className={`${tdNum} ${r.fromAnyone ? "text-rope!" : "text-ink-3!"}`}>{r.fromAnyone}</td>
                </tr>
              ))}
            </Table>
            {c.rows.length > 6 && (
              <Button variant="ghost" size="sm" onClick={() => setAll((a) => !a)}>
                {all ? "Show fewer" : `Show all ${c.rows.length} repositories`}
              </Button>
            )}
            <p className="text-body-s text-ink-3">
              Warnings come from each repository's saved checks (<SourceLink path="web/public/data/repos" />); routes from the live
              repositories graph.
            </p>
          </div>
        </>
      )}
    </LiveFrame>
  );
}

/** Part 2: count what a line-by-line scanner would flag against what the joined graph says, on both graphs. */
export function FlatVsGraph({ ev }: { ev: EvaluationData }) {
  return (
    <Section
      id="flat" n={2} title="What the graph adds over a flat list"
      intro={
        <>
          <p>
            A line-by-line scanner reads one file at a time and flags each risky fact on its own: a laptop holds AWS keys, a workflow
            lets outsiders run code, a role can hand itself more rights. Foothold puts every fact in one graph and joins them into
            routes. A route that ends at a crown jewel is a real problem; a fact on no route is not urgent.
          </p>
          <p className="text-body-s text-ink-3">
            The two panels count different things, as each label says: the bars show how much a reviewer has to read. Both are asked
            live of the hosted Relate stores.
          </p>
        </>
      }
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <AcmePanel ev={ev} />
        <ReposPanel ev={ev} />
      </div>
    </Section>
  );
}
