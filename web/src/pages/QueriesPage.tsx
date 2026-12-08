import { toast } from "sonner";
import { useLocation, useSearch } from "wouter";
import { NavBar } from "@/components/NavBar";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import { Footer } from "@/pages/landing/sections/Footer";
import { useSite } from "@/lib/DataProvider";
import { cn } from "@/lib/utils";

export default function QueriesPage() {
  const { data } = useSite();
  const search = useSearch();
  const [, navigate] = useLocation();
  const queries = data.queries;
  const name = new URLSearchParams(search).get("q");
  const q = queries.find((x) => x.name === name) ?? queries[0];
  const params = q ? Object.entries(q.params) : [];
  const cmd = q ? ["uv run foothold query stores/acme.rl --name", q.name, ...params.map(([k, v]) => `--param ${k}=${v}`)].join(" ") : "";
  // navigator.clipboard is missing outside secure contexts: fail with the same toast as a refused write.
  const copy = () => (navigator.clipboard?.writeText(cmd) ?? Promise.reject(new Error("No clipboard")))
    .then(() => toast.success("Command copied"), () => toast.error("Copy failed: select the command and copy it"));
  return (
    <main className="min-h-full bg-canvas">
      <NavBar />
      <div className="mx-auto max-w-6xl space-y-10 px-6 py-16 md:px-10">
        <header className="max-w-3xl space-y-4">
          <h1 className="font-display text-display-m text-snow md:text-display-l">Ask the graph.</h1>
          <p className="max-w-[38rem] text-body-l text-ink-2">
            Every query runs on the committed store <span className="font-mono text-[0.9em] text-snow">stores/acme.rl</span> and
            is bounded, so it also runs through Relate's read-only MCP tool.
          </p>
        </header>
        {q && (
          <div className="grid gap-8 md:grid-cols-[18rem_minmax(0,1fr)]">
            <nav aria-label="Queries">
              <ul className="space-y-1">
                {queries.map((x) => (
                  <li key={x.name}>
                    <button
                      type="button"
                      aria-current={x.name === q.name}
                      onClick={() => navigate(`/queries?q=${encodeURIComponent(x.name)}`, { replace: true })}
                      className={cn(
                        "block w-full rounded-md border px-3 py-2.5 text-left transition-[background-color,border-color,transform] duration-150 active:scale-[0.99] motion-reduce:scale-none!",
                        x.name === q.name ? "border-line-strong bg-lift shadow-[inset_0_1px_0_rgb(255_245_230/0.05)]" : "border-transparent hover:bg-snow/[0.04]",
                      )}
                    >
                      <span className="block font-mono text-code text-snow">{x.name}</span>
                      <span className="mt-0.5 block text-body-s text-ink-3">{x.question}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
            <section className="min-w-0 space-y-6" aria-live="polite">
              <h2 className="text-heading-m text-snow">{q.question}</h2>
              <CodeBlock code={q.cypher} lang="cypher" />
              {params.length > 0 && (
                <table className="w-full text-left text-body-s">
                  <caption className="label pb-2 text-left text-ink-3">Parameters</caption>
                  <tbody>
                    {params.map(([k, v]) => (
                      <tr key={k} className="border-t border-line">
                        <th scope="row" className="py-2 pr-4 font-mono text-code font-normal text-ink-2">{k}</th>
                        <td className="py-2 font-mono text-code break-all text-snow">{v}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <div className="space-y-2">
                <CodeBlock code={cmd} lang="bash" />
                <Button variant="outline" size="sm" onClick={copy}>Copy command</Button>
              </div>
              <div className="space-y-2">
                <p className="text-body-s text-ink-3">Showing {q.rows.length} of {q.total} rows</p>
                <div className="overflow-x-auto rounded-md border border-line">
                  <table className="w-full text-left text-body-s">
                    <thead className="bg-raised">
                      <tr>{q.columns.map((c) => <th key={c} scope="col" className="whitespace-nowrap px-3 py-2 font-mono text-code font-normal text-ink-3">{c}</th>)}</tr>
                    </thead>
                    <tbody>
                      {q.rows.map((r, i) => (
                        <tr key={i} className="border-t border-line">
                          {r.map((c, j) => <td key={j} className="px-3 py-2 font-mono text-code break-words text-ink-2">{String(c)}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>
        )}
      </div>
      <Footer />
    </main>
  );
}
