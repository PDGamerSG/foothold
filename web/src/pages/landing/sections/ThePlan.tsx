import { toast } from "sonner";
import { Link } from "wouter";
import { Kicker } from "@/components/Kicker";
import { Stat } from "@/components/Stat";
import { Button, buttonVariants } from "@/components/ui/button";
import type { Plan, SiteData } from "@/lib/types";
import { capitalize, numberWord, plural } from "@/lib/words";
import { Heading, Section } from "./Section";

function downloadPlan(plan: Plan) {
  const url = URL.createObjectURL(new Blob([plan.patch], { type: "text/x-diff" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "plan.patch";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("plan.patch saved");
}

export function ThePlan({ data }: { data: SiteData }) {
  const { plan, stats } = data;
  if (!plan) return null;
  const risks = data.findings.filter((f) => f.exception);
  const patches = stats.plan_patches;
  const closed = stats.closed_by_plan;
  const left = stats.routes - closed;
  const accepted = risks.filter((f) => !plan.closed.includes(f.id)).length;
  const rest = left === 0 ? ""
    : accepted === left ? `The ${left === 1 ? "route left is an accepted risk" : `${left} routes left are accepted risks`}, with an owner and an expiry date.`
    : `${capitalize(numberWord(left))} ${plural(left, "route stays", "routes stay")} open, ${accepted} of them accepted ${plural(accepted, "risk")}.`;
  return (
    <Section beat="plan" labelledBy="plan-title">
      <Kicker n="04" label="The plan" />
      <Heading id="plan-title">
        {capitalize(numberWord(patches))} {plural(patches, "patch closes", "patches close")} {numberWord(closed)} {plural(closed, "route")}
        {plan.verified ? ", verified as one change" : ""}.
      </Heading>
      <p className="mt-6 text-body-l text-ink-2">
        The plan picks the fewest tested patches that close every route a patch can close, applies them together to a copy of
        the configuration and scans again. {closed} of {stats.routes} routes close and{" "}
        {stats.flows_broken === 0 ? "no intended flow breaks" : `${stats.flows_broken} intended ${plural(stats.flows_broken, "flow breaks", "flows break")}`}. {rest}
      </p>
      <div className="mt-8 flex flex-wrap gap-x-12 gap-y-6">
        <Stat value={closed} suffix={` of ${stats.routes}`} label="Routes closed" />
        <Stat value={stats.flows_broken} label="Intended flows broken" />
        <Stat value={plan.lines_changed} label="Lines changed" />
      </div>
      <div className="mt-8 flex flex-wrap gap-3">
        <Button size="lg" onClick={() => downloadPlan(plan)}>Download plan.patch</Button>
        <Link href="/plan" className={buttonVariants({ variant: "outline", size: "lg" })}>Open the plan</Link>
      </div>

      <ol className="mt-10 rounded-lg border border-line-strong bg-raised/90 backdrop-blur-md md:w-[660px]">
        {plan.steps.map((s) => (
          <li key={s.candidate} className="grid grid-cols-[2.25rem_1fr] gap-x-3 border-t border-line px-5 py-4 first:border-t-0">
            <span className="font-mono text-code text-rope">{String(s.order).padStart(2, "0")}</span>
            <div className="min-w-0 space-y-1.5">
              <p className="text-heading-s break-words text-snow">{s.title}</p>
              <p className="label text-ink-3">{s.lines_changed} {plural(s.lines_changed, "line")}</p>
              {s.needs && s.needs.length > 0 && (
                <div className="rounded-sm bg-chalk-tint px-2.5 py-2 text-chalk">
                  <p className="label">Needs {s.needs.length === 1 ? "one input" : `${numberWord(s.needs.length)} inputs`}</p>
                  {s.needs.map((n) => <p key={n} className="mt-1 text-body-s break-words">{n}</p>)}
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>

      {risks.map((f) => (
        <article key={f.id} className="mt-4 rounded-lg border border-chalk/60 bg-raised/90 p-5 backdrop-blur-md md:w-[660px]">
          <p className="label text-chalk">Accepted risk · until {f.exception!.expires}</p>
          <h3 className="mt-2 text-heading-s text-snow">
            {f.foothold.name} → {f.jewel.name} <span className="font-mono text-code text-ink-3">{f.id}</span>
          </h3>
          <p className="mt-2 text-body-s text-ink-2">{f.exception!.reason}</p>
          <p className="label mt-3 text-ink-3">Approved by {f.exception!.approved_by}</p>
        </article>
      ))}
    </Section>
  );
}
