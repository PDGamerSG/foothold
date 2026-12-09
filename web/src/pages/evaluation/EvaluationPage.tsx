import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";
import { Kicker } from "@/components/Kicker";
import { Skeleton } from "@/components/ui/skeleton";
import { loadEvaluation, type EvaluationData } from "@/lib/evaluation";
import { Footer } from "@/pages/landing/sections/Footer";
import { FlatVsGraph } from "./FlatVsGraph";
import { Headline } from "./Headline";
import { Limits } from "./Limits";
import { Rehearsals } from "./Rehearsals";
import { Speed } from "./Speed";

const TERMS: [string, string][] = [
  ["Foothold", "A way in that someone outside your control may already have: any GitHub user, the maintainer of an action you use, a developer's laptop."],
  ["Crown jewel", "Data that must not leak, such as the production customer bucket or the database password."],
  ["Route", "A chain of permissions from a foothold to a crown jewel."],
  ["Hop", "One link in a route: a single fact, such as “this workflow can act as this AWS role”."],
  ["Choke point", "A node or hop that many routes pass through. Removing it closes all of them at once."],
  ["Reachable or unknown", "Reachable: every hop is proven from the files. Unknown: one hop depends on something files cannot settle."],
  ["Intended flow", "Access the business needs, written down in advance. A fix that breaks one is rejected."],
];

const PARTS = [
  ["headline", "The headline numbers"], ["flat", "Graph against a flat list"], ["rehearse", "Fixes rehearsed"],
  ["speed", "Speed on Relate"], ["limits", "Misses and limits"],
] as const;

export default function EvaluationPage() {
  const [ev, setEv] = useState<EvaluationData | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    loadEvaluation()
      .then((d) => live && setEv(d))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, []);

  return (
    <AppShell title="Evaluation">
      <div className="mx-auto max-w-6xl space-y-14 px-6 py-12 md:px-10">
        <header className="space-y-6">
          <div className="max-w-3xl space-y-4">
            <Kicker label="Evaluation" />
            <h1 className="font-display text-display-m text-snow">Does it work?</h1>
            <p className="text-body-l text-ink-2">
              Foothold says it finds every route from a way in to your production data. This page tests that claim against answers
              Foothold did not write, shows what the joined graph adds over a plain list of warnings, and ends with what it misses.
              Every number comes from a committed result file or a query you can watch run.
            </p>
          </div>
          <DataNote
            what="Measured results and known misses. The speed test runs on the graph picked here; every other part names its own source."
            supports={["acme", "repos"]}
          />
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
            <div className="space-y-3 rounded-lg border border-line p-4">
              <p className="label text-ink-3">Words used on this page</p>
              <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                {TERMS.map(([t, d]) => (
                  <div key={t} className="min-w-0">
                    <dt className="text-body-s font-semibold text-snow">{t}</dt>
                    <dd className="text-body-s text-ink-2">{d}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <nav aria-label="Parts of this page" className="space-y-2 rounded-lg border border-line p-4">
              <p className="label text-ink-3">On this page</p>
              <ol className="space-y-1.5">
                {PARTS.map(([id, label], i) => (
                  <li key={id}>
                    <a href={`#${id}`} className="text-body-s text-ink-2 hover:text-snow">
                      <span className="mr-2 text-ink-3 tabular-nums">{i + 1}</span>{label}
                    </a>
                  </li>
                ))}
              </ol>
            </nav>
          </div>
        </header>

        {ev ? (
          <>
            <Headline ev={ev} />
            <FlatVsGraph ev={ev} />
            <Rehearsals ev={ev} />
            <Speed ev={ev} />
            <Limits ev={ev} />
          </>
        ) : error ? (
          <div className="rounded-lg border border-chalk/40 bg-chalk-tint p-4" role="alert">
            <p className="text-body-m text-snow">The evaluation results did not load.</p>
            <p className="text-body-s text-ink-2">{error}. Reload the page to try again.</p>
          </div>
        ) : (
          <div className="space-y-4" role="status" aria-label="Loading the evaluation results">
            <Skeleton className="h-8 w-64" />
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-44 rounded-lg" />)}
            </div>
          </div>
        )}
      </div>
      <Footer />
    </AppShell>
  );
}
