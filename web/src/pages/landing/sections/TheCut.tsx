import { motion, type Variants } from "motion/react";
import { CodeBlock } from "@/components/CodeBlock";
import { Kicker } from "@/components/Kicker";
import { VerdictChip } from "@/components/VerdictChip";
import { closesCount, cutOf } from "@/lib/data";
import { EASE_OUT } from "@/lib/motion";
import type { Finding, SiteData } from "@/lib/types";
import { plural } from "@/lib/words";
import { C } from "@/scene/palette";
import { breaksLabel, diffBody, diffFile, rejectedFixes } from "../copy";
import { Heading, Section } from "./Section";

const INK_3 = "#7c8781"; // --color-ink-3; motion interpolates hex, not var()

// The flows tick in one every 60 ms, starting half a second into the cut (which takes 0.9 s), so they land as the rope parts.
const list = (reduced: boolean): Variants => ({
  off: {},
  on: { transition: reduced ? {} : { delayChildren: 0.5, staggerChildren: 0.06 } },
});
const row = (reduced: boolean, colour: string): Variants => ({
  off: { color: INK_3 },
  on: { color: colour, transition: { duration: reduced ? 0 : 0.2, ease: EASE_OUT } },
});
const tick = (reduced: boolean): Variants => ({
  off: { opacity: 0, scale: reduced ? 1 : 0.5 },
  on: { opacity: 1, scale: 1, transition: { duration: reduced ? 0 : 0.2, ease: EASE_OUT } },
});

export function TheCut({ data, finding, cutOn, reduced }: { data: SiteData; finding: Finding; cutOn: boolean; reduced: boolean }) {
  const c = cutOf(finding);
  if (!c) return null;
  const { fix } = c;
  const flows = data.flows.length;
  const broken = new Set(fix.broken_flows ?? []);
  const kept = flows - broken.size;
  const file = fix.diff ? diffFile(fix.diff) : null;
  const rejected = rejectedFixes(finding);
  const closes = closesCount(fix);

  return (
    <Section beat="cut" labelledBy="cut-title">
      <Kicker n="03" label="The cut" />
      <Heading id="cut-title">
        Cut the rope. <br className="max-md:hidden" />Keep the deploy.
      </Heading>
      <p className="mt-6 text-body-l text-ink-2">
        Foothold tried {finding.fixes.length} candidate fixes for this route, each on a copy of the configuration, and scanned
        again. The best one cuts pitch {c.index + 1} and {broken.size === 0 ? "keeps every intended flow working" : `keeps ${kept} of ${flows} intended flows`}.
      </p>

      <article className="mt-8 max-w-[540px] rounded-lg border border-line-strong bg-raised/90 p-5 backdrop-blur-md">
        <p className="label text-ink-3">Best tested fix · 1 of {finding.fixes.length} candidates</p>
        <h3 className="mt-2 text-heading-m wrap-anywhere text-snow">{fix.title}</h3>
        <div className="mt-3 flex flex-wrap gap-1.5">
          <VerdictChip verdict="fixed">Closes {closes} {plural(closes, "route")}</VerdictChip>
          <VerdictChip verdict="fixed">{kept} of {flows} flows kept</VerdictChip>
          {fix.lines_changed !== null && (
            <VerdictChip verdict="neutral">{fix.lines_changed} {plural(fix.lines_changed, "line")}{file ? ` · ${file}` : ""}</VerdictChip>
          )}
        </div>
        {fix.diff && <CodeBlock code={diffBody(fix.diff)} lang="diff" className="mt-4" />}
        {rejected.length > 0 && (
          <>
            <p className="label mt-5 text-ink-3">Tried and rejected</p>
            <ul className="mt-2">
              {rejected.map((r) => (
                <li key={r.candidate} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5 border-t border-line py-2.5">
                  <span className="min-w-0 text-body-s wrap-anywhere text-ink-2">{r.title}</span>
                  <VerdictChip verdict="reachable" className="shrink-0">{breaksLabel(r)}</VerdictChip>
                </li>
              ))}
            </ul>
          </>
        )}
      </article>

      {/* On wide screens it sits beside the canvas, just under the cut point (the X and its callout are above it). */}
      <motion.div
        initial={false}
        animate={cutOn ? "on" : "off"}
        variants={list(reduced)}
        className="mt-8 w-full max-w-64 rounded-md border border-lichen/60 bg-canvas/85 p-4 backdrop-blur-md lg:absolute lg:top-[calc(50%+3rem)] lg:right-20 lg:mt-0"
      >
        <p className="label text-lichen">Intended flows after the fix</p>
        <ul className="mt-3 space-y-1.5 font-mono text-code">
          {data.flows.map((f) => (
            <motion.li key={f.id} variants={row(reduced, broken.has(f.id) ? C.rope : C.lichen)} className="flex items-center gap-2">
              <motion.span aria-hidden variants={tick(reduced)} className="w-3">{broken.has(f.id) ? "✗" : "✓"}</motion.span>
              <span>{f.id}</span>
              <span className="sr-only">{broken.has(f.id) ? "broken" : "kept"}</span>
            </motion.li>
          ))}
        </ul>
      </motion.div>
    </Section>
  );
}
