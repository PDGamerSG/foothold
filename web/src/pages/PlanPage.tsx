import { Link } from "wouter";
import { toast } from "sonner";
import { NavBar } from "@/components/NavBar";
import { Kicker } from "@/components/Kicker";
import { Stat } from "@/components/Stat";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import { Button, buttonVariants } from "@/components/ui/button";
import { Footer } from "@/pages/landing/sections/Footer";
import { PlanSteps } from "@/pages/plan/PlanSteps";
import { useSite } from "@/lib/DataProvider";
import { saveText } from "@/lib/download";
import { cn } from "@/lib/utils";
import { capitalize, plural } from "@/lib/words";

const CMD = "uv run foothold fix fixtures/acme --plan --patch-dir scans/plan";
/** A route ID that opens the route in the explorer. */
const ID_LINK = cn(buttonVariants({ variant: "secondary", size: "xs" }), "font-mono");

export default function PlanPage() {
  const { data } = useSite();
  const plan = data.plan;
  if (!plan) {
    return <main className="min-h-full bg-canvas"><NavBar /><p className="p-20 text-ink-3">This scan has no remediation plan.</p></main>;
  }
  const download = () => {
    saveText(plan.patch, "plan.patch", "text/x-diff");
    toast.success("plan.patch downloaded");
  };
  const accepted = data.findings.filter((f) => f.exception);
  return (
    <main className="min-h-full bg-canvas">
      <NavBar />
      <div className="mx-auto max-w-5xl space-y-14 px-6 py-16 md:px-10">
        <header className="space-y-8">
          <div className="space-y-3">
            <Kicker label="Remediation plan" />
            <h1 className="font-display text-display-m text-snow md:text-display-l">{plan.steps.length} patches{plan.verified ? ", verified as one change" : ""}.</h1>
          </div>
          <div className="grid grid-cols-2 gap-6 border-t border-line pt-6 md:grid-cols-4">
            <Stat value={plan.closed.length} label="Routes closed" />
            <Stat value={plan.uncovered.length} label={`${capitalize(plural(plan.uncovered.length, "route"))} left open, as accepted risk`} />
            <Stat value={plan.lines_changed} label="Lines changed" />
            <Stat value={plan.opened.length} label="Routes opened" />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={download}>Download plan.patch</Button>
            <VerdictChip verdict={plan.verified ? "fixed" : "unknown"}>{plan.verified ? "Checked as one change" : "Not verified"}</VerdictChip>
          </div>
          <CodeBlock code={CMD} lang="bash" />
        </header>

        <section className="space-y-4" aria-labelledby="steps">
          <h2 id="steps" className="text-heading-m text-snow">Steps</h2>
          <PlanSteps data={data} />
        </section>

        {accepted.length > 0 && (
          <section className="space-y-4" aria-labelledby="risk">
            <h2 id="risk" className="text-heading-m text-snow">Accepted risk</h2>
            <div className="grid gap-3 md:grid-cols-2">
              {accepted.map((f) => (
                <article key={f.id} className="surface space-y-2 rounded-lg p-4">
                  <div className="flex items-center justify-between gap-3">
                    <Link href={`/explore?route=${f.id}`} className={ID_LINK}>{f.id}</Link>
                    <VerdictChip verdict="unknown">{capitalize(f.exception!.state)} until {f.exception!.expires}</VerdictChip>
                  </div>
                  <p className="text-body-s text-ink-2">{f.foothold.name} to {f.jewel.name}</p>
                  <p className="text-body-s text-ink-3">{f.exception!.reason}</p>
                  <p className="text-body-s text-ink-3">Approved by {f.exception!.approved_by}</p>
                </article>
              ))}
            </div>
          </section>
        )}

        {plan.uncovered.length > 0 && (
          <section className="space-y-3" aria-labelledby="uncovered">
            <h2 id="uncovered" className="text-heading-m text-snow">Uncovered</h2>
            <p className="text-body-s text-ink-3">Routes no patch in this plan closes.</p>
            <ul className="flex flex-wrap gap-2">
              {plan.uncovered.map((id) => (
                <li key={id}><Link href={`/explore?route=${id}`} className={ID_LINK}>{id}</Link></li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <Footer />
    </main>
  );
}
