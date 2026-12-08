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
    <Section beat="hero" labelledBy="hero-title" className="pt-16">
      <p className="label flex items-center gap-2.5 text-ink-2">
        <span aria-hidden className="size-1.5 rounded-full bg-rope" />
        Pre-merge attack-path check · built on Relate
      </p>
      <h1 id="hero-title" className="mt-6 font-display text-display-m text-snow md:text-display-xl">
        Every breach <br className="max-md:hidden" />starts with <br className="max-md:hidden" />a <em className="text-rope italic">foothold</em>.
      </h1>
      <p className="mt-6 max-w-[540px] text-body-l text-ink-2">
        Foothold joins developer identities, AI agents, GitHub Actions and AWS IAM into one graph. It finds every route from a
        foothold to your production data, shows the file and line behind each hop, and tests which fix cuts the route and keeps
        every intended flow working.
      </p>
      <div className="mt-8 flex flex-wrap gap-3">
        <Link href={`/explore?route=${HERO_ROUTE}`} className={buttonVariants({ size: "lg" })}>Explore the {orgName(data)} scan</Link>
        <a href="#start" className={buttonVariants({ variant: "outline", size: "lg" })}>Run it in 60 seconds</a>
      </div>
      <div className="mt-12 flex flex-wrap gap-x-12 gap-y-6 border-t border-line pt-6 md:w-[680px]">
        <Stat value={stats.routes} label="Routes to production data" />
        <Stat value={stats.closed_by_plan} suffix={` of ${stats.routes}`} label={`Closed by ${stats.plan_patches} tested patches`} />
        <Stat value={stats.flows_broken} label="Intended flows broken" />
      </div>
    </Section>
  );
}
