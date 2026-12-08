import { Kicker } from "@/components/Kicker";
import { Pitch } from "@/components/Pitch";
import type { Finding, SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { capitalize, numberWord, plural } from "@/lib/words";
import { BEATS } from "../beats";
import { Heading, Section } from "./Section";

const FIRST_PITCH = BEATS.indexOf("pitch1");

/** The hero route, pitch by pitch. Each card is its own beat, so the camera climbs as the cards pass the middle of the screen. */
export function OneRoute({ data, finding, beat }: { data: SiteData; finding: Finding; beat: number }) {
  const n = finding.hops.length;
  return (
    <Section labelledBy="route-title" className="items-start">
      <Kicker n="02" label="One route" />
      <Heading id="route-title">{capitalize(numberWord(n))} {plural(n, "pitch", "pitches")} from a pull request to customer data.</Heading>
      <p className="mt-6 text-body-l text-ink-2">
        Route {finding.id} climbs from {finding.foothold.name} to {finding.jewel.name}. Every pitch is one relationship in the
        graph, with the file and line it comes from and the ATT&CK technique it maps to.
      </p>
      <ol className="mt-4">
        {finding.hops.slice(0, 4).map((hop, i) => (
          <li key={hop.id} data-beat={BEATS[FIRST_PITCH + i]} className="flex min-h-[45vh] items-center">
            <div
              className={cn(
                // Evidence excerpts hold long tokens (ARNs, policy actions): let them wrap rather than widen the card.
                "w-full min-w-0 rounded-lg border bg-raised/85 p-4 backdrop-blur-md transition-colors duration-200 [&_p]:wrap-anywhere",
                beat === FIRST_PITCH + i ? "border-line-strong" : "border-line",
              )}
            >
              <Pitch index={i} hop={hop} evidence={data.evidence} active={beat === FIRST_PITCH + i} />
            </div>
          </li>
        ))}
      </ol>
    </Section>
  );
}
