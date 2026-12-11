import { Link } from "wouter";
import { Stat } from "@/components/Stat";
import { buttonVariants } from "@/components/ui/button";
import { orgName } from "@/lib/data";
import type { SiteData } from "@/lib/types";
import { HERO_ROUTE } from "../copy";
import { Section } from "./Section";

export function Hero({ data }: { data: SiteData }) {
  const { stats } = data;
  return (
    <Section beat="hero" labelledBy="hero-title" className="pt-8">
      {/* Three stacked lines on every screen, condensed and heavy, one colour: the type is the picture. */}
      <h1 id="hero-title" className="font-display text-[4rem] leading-[0.86] tracking-[-0.015em] text-snow md:text-display-xl">
        Every breach <br />starts with <br />a foothold.
      </h1>
      <p className="mt-8 max-w-[36rem] text-body-l text-ink-2">
        Foothold is a pre-merge attack-path check built on Relate. It joins developer identities, AI agents, GitHub Actions
        and AWS IAM into one graph and finds every route from a foothold to your production data. It shows the file and
        line behind each hop, and tests which fix cuts the route and keeps every intended flow working.
      </p>
      <div className="mt-8 flex flex-wrap gap-3">
        <Link href="/tour" className={buttonVariants({ size: "lg" })}>Start here: a 3-minute tour</Link>
        <Link href="/dashboard" className={buttonVariants({ variant: "outline", size: "lg" })}>Open the live dashboard</Link>
        <Link href="/repos/add" className={buttonVariants({ variant: "outline", size: "lg" })}>Add your own repository</Link>
      </div>
      {/* Judges arrive here first: the three pages that show it running, without installing anything. */}
      <p className="mt-5 flex flex-wrap items-center gap-x-1 gap-y-1 text-body-s text-ink-3">
        <span className="mr-1">No install:</span>
        <Link href="/demo" className={buttonVariants({ variant: "link", size: "sm" })}>watch the 2-minute demo</Link>
        <span aria-hidden>·</span>
        <Link href={`/explore?route=${HERO_ROUTE}`} className={buttonVariants({ variant: "link", size: "sm" })}>explore a route in the {orgName(data)} example</Link>
        <span aria-hidden>·</span>
        <Link href="/try" className={buttonVariants({ variant: "link", size: "sm" })}>try a pull request</Link>
        <span aria-hidden>·</span>
        <Link href="/repos" className={buttonVariants({ variant: "link", size: "sm" })}>scan a real repository</Link>
        <span aria-hidden>·</span>
        <Link href="/console" className={buttonVariants({ variant: "link", size: "sm" })}>run your own Cypher</Link>
      </p>
      <div className="mt-10 flex flex-wrap gap-x-12 gap-y-6 border-t border-line pt-6">
        <Stat value={stats.routes} label={`Attack paths to production data${stats.all_routes ? ` (${stats.all_routes} routes in all)` : ""}`} />
        <Stat value={stats.closed_by_plan} suffix={` of ${stats.routes}`} label={`Closed by ${stats.plan_patches} tested patches`} />
        <Stat value={stats.flows_broken} label="Intended flows broken" />
      </div>
    </Section>
  );
}
