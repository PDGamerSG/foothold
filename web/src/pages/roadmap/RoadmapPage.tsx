import { ArrowUpRightIcon } from "lucide-react";
import { Link } from "wouter";
import { AppShell } from "@/components/AppShell";
import { Kicker } from "@/components/Kicker";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Footer } from "@/pages/landing/sections/Footer";
import { AREA_NAMES, ROADMAP, STAGES, type RoadmapItem, type Stage } from "./roadmap";

function Item({ item, stage }: { item: RoadmapItem; stage: Stage }) {
  const body = (
    <>
      <p className="label text-ink-3">{AREA_NAMES[item.area]}</p>
      <p className="flex items-start justify-between gap-2 text-heading-s text-snow">
        {item.title}
        {item.href && <ArrowUpRightIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3 group-hover:text-rope" />}
      </p>
      <p className="text-body-s text-ink-3">{item.why}</p>
    </>
  );
  const cls = cn("surface group block h-full space-y-1.5 rounded-lg p-4", stage === "shipped" && "border-l-2 border-l-rope", item.href && "hover:border-line-hover");
  const link = item.href?.startsWith("https://")
    ? <a href={item.href} className={cls}>{body}</a>
    : item.href ? <Link href={item.href} className={cls}>{body}</Link> : <div className={cls}>{body}</div>;
  return <li>{link}</li>;
}

export default function RoadmapPage() {
  return (
    <AppShell title="Roadmap">
      <div className="mx-auto max-w-6xl space-y-14 px-6 py-12 md:px-10">
        <header className="space-y-3">
          <Kicker label="Roadmap" />
          <h1 className="max-w-4xl font-display text-display-m text-snow">What Foothold does today, and what comes next</h1>
          <p className="max-w-3xl text-body-l text-ink-2">
            Every shipped item opens the page that shows it working. The plans after it are ordered by what a team adopting
            Foothold would hit first.
          </p>
        </header>
        {STAGES.map((s) => (
          <section key={s.id} aria-labelledby={`stage-${s.id}`} className="space-y-4">
            <div className="flex items-baseline justify-between gap-4 border-b border-line pb-2">
              <h2 id={`stage-${s.id}`} className="text-heading-m text-snow">{s.title}</h2>
              <p className="text-body-s text-ink-3">{s.blurb}</p>
            </div>
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {ROADMAP[s.id].map((item) => <Item key={item.title} item={item} stage={s.id} />)}
            </ul>
          </section>
        ))}
        <section className="surface flex flex-col gap-4 rounded-lg p-6 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <h2 className="text-heading-m text-snow">See what is shipped, working</h2>
            <p className="text-body-s text-ink-3">The two-minute demo plays the whole workflow on the example scan.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/demo" className={buttonVariants()}>Watch the demo</Link>
            <a href="https://github.com/PDGamerSG/foothold" className={buttonVariants({ variant: "outline" })}>Code on GitHub</a>
          </div>
        </section>
      </div>
      <Footer />
    </AppShell>
  );
}
